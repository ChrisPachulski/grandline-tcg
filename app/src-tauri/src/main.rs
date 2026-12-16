// Grandline shell: one window that shows a splash, starts the bundled local service (browser/desktop.py) on a
// background thread and then opens the service's page. If the service cannot start, the splash says why and names
// the log. Settings (python, cards) are read from settings.json in the app's config folder, and the environment
// overrides them. The service is stopped when the app quits (stdin closed, then killed if it lingers).
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use serde::Deserialize;
use std::fs::File;
use std::io::{BufRead, BufReader};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::{Duration, Instant};
use tauri::webview::PageLoadEvent;
use tauri::{AppHandle, Manager, RunEvent};

const START_TIMEOUT: Duration = Duration::from_secs(25);
const STOP_GRACE: Duration = Duration::from_secs(3);

#[derive(Clone, Debug, PartialEq)]
struct Settings {
    python: String,
    cards: String,
}

// What settings.json may hold. Missing keys keep their defaults; unknown keys (such as "engine" and "editable"
// from older versions) are ignored.
#[derive(Deserialize, Default)]
struct SavedSettings {
    python: Option<String>,
    cards: Option<String>,
}

struct Desktop {
    child: Mutex<Option<Child>>,
    failure: Mutex<Option<String>>,
}

impl Desktop {
    // Closing stdin ends desktop.py; one that does not end within STOP_GRACE is killed.
    fn stop(&self) {
        let Ok(mut slot) = self.child.lock() else { return };
        if let Some(mut child) = slot.take() {
            drop(child.stdin.take());
            let start = Instant::now();
            while matches!(child.try_wait(), Ok(None)) && start.elapsed() < STOP_GRACE {
                std::thread::sleep(Duration::from_millis(30));
            }
            if matches!(child.try_wait(), Ok(None)) {
                let _ = child.kill();
            }
            let _ = child.wait();
        }
    }
}

// A variable from the process environment, unset when empty.
fn env_var(name: &str) -> Option<String> {
    std::env::var(name).ok().filter(|v| !v.is_empty())
}

// Defaults built from the home folder; the saved file overrides them, the environment (env) overrides both.
fn load_settings(home: &Path, path: &Path, env: impl Fn(&str) -> Option<String>) -> Settings {
    // The first interpreter that exists. The project targets Python 3.11 or newer.
    let pythons = [
        home.join("anaconda3").join("bin").join("python3"),
        PathBuf::from("/opt/homebrew/bin/python3"),
        PathBuf::from("/usr/local/bin/python3"),
    ];
    let python = pythons.iter().find(|p| p.exists()).unwrap_or(&pythons[0]);
    let saved = std::fs::read_to_string(path)
        .ok()
        .and_then(|text| serde_json::from_str::<SavedSettings>(&text).ok())
        .unwrap_or_default();
    let python = saved.python.unwrap_or_else(|| python.to_string_lossy().into_owned());
    let cards = saved
        .cards
        .unwrap_or_else(|| home.join("grandline-game").join("assets").join("cards").to_string_lossy().into_owned());
    Settings { python: env("GRANDLINE_PYTHON").unwrap_or(python), cards: env("GRANDLINE_CARDS").unwrap_or(cards) }
}

// The script that puts a failure into the splash: the text is a JSON string literal set as textContent, so no
// character in it is read as script or markup.
fn failure_script(text: &str) -> String {
    let literal = serde_json::to_string(text).unwrap_or_else(|_| "\"Grandline could not start.\"".into());
    format!("document.getElementById('status').textContent = {literal};")
}

// The first line desktop.py prints is its port.
fn parse_port(line: &str) -> Option<u16> {
    line.trim().parse::<u16>().ok().filter(|n| *n > 0)
}

// Starts desktop.py and waits for its port. The child is kept in Desktop at once, so quitting during the wait
// still stops it.
fn start_desktop(app: &AppHandle, settings: &Settings) -> Result<u16, String> {
    let desktop = app.state::<Desktop>();
    let root = app.path().resource_dir().map_err(|e| e.to_string())?;
    let script = root.join("browser/desktop.py");
    let script = if script.is_file() { script } else { Path::new(env!("CARGO_MANIFEST_DIR")).join("../../browser/desktop.py") };
    let dir = app.path().app_log_dir().map_err(|e| e.to_string())?;
    std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    let log_path = dir.join("desktop.log");
    let log = File::create(&log_path).map_err(|e| format!("Could not write {}: {e}", log_path.display()))?;
    let mut child = Command::new(&settings.python)
        .args(["-B", "-u"])
        .arg(&script)
        .env("GRANDLINE_CARDS", &settings.cards)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::from(log))
        .spawn()
        .map_err(|e| format!("Could not start {}: {e}. See {}", settings.python, log_path.display()))?;
    let stdout = child.stdout.take().ok_or("The local service has no output.")?;
    *desktop.child.lock().map_err(|e| e.to_string())? = Some(child);
    let (tx, rx) = std::sync::mpsc::channel();
    std::thread::spawn(move || {
        let mut line = String::new();
        let _ = BufReader::new(stdout).read_line(&mut line);
        let _ = tx.send(line);
    });
    match rx.recv_timeout(START_TIMEOUT).ok().as_deref().and_then(parse_port) {
        Some(port) => Ok(port),
        None => {
            desktop.stop();
            Err(format!("Could not start the local table. See {}", log_path.display()))
        }
    }
}

fn show_failure(app: &AppHandle, text: String) {
    let script = failure_script(&text);
    if let Ok(mut slot) = app.state::<Desktop>().failure.lock() {
        *slot = Some(text);
    }
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.eval(script);
    }
}

fn main() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_macos_fps::init())
        // A failure found before the splash finished loading is shown once it has.
        .on_page_load(|webview, payload| {
            if payload.event() == PageLoadEvent::Finished
                && payload.url().scheme() != "http"
                && let Some(text) = webview.app_handle().state::<Desktop>().failure.lock().ok().and_then(|f| f.clone())
            {
                let _ = webview.eval(failure_script(&text));
            }
        })
        .setup(|app| {
            let home = app.path().home_dir()?;
            let settings_path = app.path().app_config_dir()?.join("settings.json");
            let mut settings = load_settings(&home, &settings_path, env_var);
            let runtime = app.path().resource_dir()?.join("runtime/bin/python3.11");
            if runtime.is_file() && std::env::var_os("GRANDLINE_PYTHON").is_none() {
                settings.python = runtime.to_string_lossy().into_owned();
            }
            app.manage(Desktop { child: Mutex::new(None), failure: Mutex::new(None) });
            if let Some(w) = app.get_webview_window("main") {
                let _ = w.set_size(tauri::LogicalSize::new(1440.0, 900.0));
                let _ = w.center();
            }
            let handle = app.handle().clone();
            std::thread::spawn(move || {
                let opened = start_desktop(&handle, &settings).and_then(|port| {
                    let url = tauri::Url::parse(&format!("http://127.0.0.1:{port}/")).map_err(|e| e.to_string())?;
                    let window = handle.get_webview_window("main").ok_or("The main window is gone.")?;
                    window.navigate(url).map_err(|e| e.to_string())
                });
                if let Err(text) = opened {
                    show_failure(&handle, text);
                }
            });
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building Grandline");
    app.run(|handle, event| {
        if let RunEvent::Exit = event {
            handle.state::<Desktop>().stop();
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicU64, Ordering};

    static TMP_SEQ: AtomicU64 = AtomicU64::new(0);

    fn temp_dir(tag: &str) -> PathBuf {
        let id = TMP_SEQ.fetch_add(1, Ordering::Relaxed);
        let dir = std::env::temp_dir().join(format!("grandline-test-{tag}-{}-{id}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        dir
    }

    fn no_env(_: &str) -> Option<String> {
        None
    }

    #[test]
    fn load_settings_reads_saved_file_and_falls_back_cleanly() {
        let dir = temp_dir("settings");
        let saved_path = dir.join("settings.json");
        let defaults = load_settings(&dir, &saved_path, no_env);
        assert_eq!(Path::new(&defaults.cards), dir.join("grandline-game/assets/cards"));
        assert!(defaults.python.ends_with("python3"));

        std::fs::write(&saved_path, r#"{"python": "/custom/python3", "cards": "/custom/cards"}"#).unwrap();
        let loaded = load_settings(&dir, &saved_path, no_env);
        assert_eq!(loaded, Settings { python: "/custom/python3".into(), cards: "/custom/cards".into() });

        // A missing key keeps its default.
        std::fs::write(&saved_path, r#"{"cards": "/custom/cards"}"#).unwrap();
        let partial = load_settings(&dir, &saved_path, no_env);
        assert_eq!(partial.python, defaults.python);
        assert_eq!(partial.cards, "/custom/cards");

        // The environment overrides the saved file.
        std::fs::write(&saved_path, r#"{"python": "/custom/python3", "cards": "/custom/cards"}"#).unwrap();
        let env = |name: &str| (name == "GRANDLINE_PYTHON").then(|| "/env/python3".to_string());
        let overridden = load_settings(&dir, &saved_path, env);
        assert_eq!(overridden, Settings { python: "/env/python3".into(), cards: "/custom/cards".into() });

        // Corrupt JSON falls back to defaults without panicking.
        std::fs::write(&saved_path, "{broken json").unwrap();
        assert_eq!(load_settings(&dir, &saved_path, no_env), defaults);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn load_settings_accepts_an_old_settings_file() {
        let dir = temp_dir("old-settings");
        let saved_path = dir.join("settings.json");
        let old = r#"{"python": "/old/python3", "engine": "/old/engine/serve.py", "cards": "/old/cards", "editable": true}"#;
        std::fs::write(&saved_path, old).unwrap();
        let loaded = load_settings(&dir, &saved_path, no_env);
        assert_eq!(loaded, Settings { python: "/old/python3".into(), cards: "/old/cards".into() });
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn failure_script_sets_text_only() {
        let text = "Could not start \"py\" </p><script>alert(1)</script>\\ x\nSee /tmp/desktop.log";
        let script = failure_script(text);
        let prefix = "document.getElementById('status').textContent = ";
        assert!(script.starts_with(prefix) && script.ends_with(';'));
        let literal = &script[prefix.len()..script.len() - 1];
        assert_eq!(serde_json::from_str::<String>(literal).unwrap(), text);
        assert!(!literal.contains("\n"));
    }

    #[test]
    fn parse_port_takes_only_a_port() {
        assert_eq!(parse_port("48787\n"), Some(48787));
        assert_eq!(parse_port(""), None);
        assert_eq!(parse_port("0\n"), None);
        assert_eq!(parse_port("Traceback (most recent call last):\n"), None);
    }
}
