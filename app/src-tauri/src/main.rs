// Grandline shell: one window, the rules engine as a child process (serve.py over JSON lines), its lines
// relayed to the web view on a channel and back with a command, card faces served from the card image
// folder on the cards:// scheme, settings kept as JSON in the app's config folder. The engine is
// stopped when the app quits (stdin closed, then killed if it lingers).
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use serde::{Deserialize, Serialize};
use std::fs::File;
use std::io::{BufRead, BufReader, Write};
use std::net::{Shutdown, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};
use tauri::ipc::Channel;
use tauri::{AppHandle, Manager, RunEvent, State};

#[derive(Serialize, Deserialize, Clone, Debug)]
struct Settings {
    python: String,
    engine: String,
    cards: String,
    #[serde(default)]
    editable: bool,
}

#[derive(Serialize, Clone)]
#[serde(tag = "kind", rename_all = "snake_case")]
enum ShellMsg {
    Line { line: String },
    Exit { code: Option<i32>, log: String },
}

// Scripted runs (README "Driving the app"): GL_AUTOPLAY=<turns> plays that many turns through the
// screen's own controls, GL_TOUR=1 tours the screens outside the duel (src/tour.ts), GL_OUT=<dir> is where
// the report and picture go, then the app quits.
#[derive(Serialize, Clone)]
struct RunConfig {
    autoplay: Option<u32>,
    out: Option<String>,
    seed: Option<u64>,
    tour: bool,
}

type Sink = Arc<Mutex<Option<Channel<ShellMsg>>>>;

#[derive(Default)]
struct Engine {
    child: Arc<Mutex<Option<Child>>>,
    stdin: Option<ChildStdin>,
    sink: Sink,
}

#[derive(Default)]
struct RemoteTable {
    stream: Option<TcpStream>,
    sink: Sink,
}

struct Desktop {
    child: Mutex<Option<Child>>,
}

impl Desktop {
    fn stop(&self) {
        let Ok(mut slot) = self.child.lock() else { return };
        if let Some(mut child) = slot.take() {
            drop(child.stdin.take());
            let start = Instant::now();
            while matches!(child.try_wait(), Ok(None)) && start.elapsed() < Duration::from_secs(3) {
                std::thread::sleep(Duration::from_millis(30));
            }
            if matches!(child.try_wait(), Ok(None)) {
                let _ = child.kill();
            }
            let _ = child.wait();
        }
    }
}

struct Shell {
    engine: Mutex<Engine>,
    remote: Mutex<RemoteTable>,
    settings: Mutex<Settings>,
    settings_path: PathBuf,
    log_path: PathBuf,
}

fn env_or(name: &str, fallback: PathBuf) -> String {
    std::env::var(name).ok().filter(|v| !v.is_empty()).unwrap_or_else(|| fallback.to_string_lossy().into_owned())
}

// Defaults built from the home folder; the saved file overrides them, the environment overrides both.
fn load_settings(home: &Path, path: &Path) -> Settings {
    let project = home.join("grandline-game");
    // A nested release checkout and the original prototype can coexist. Prefer the
    // release engine while retaining support for a checkout directly in project.
    let release = project.join("release/engine/serve.py");
    let engine = if release.is_file() { release } else { project.join("engine/serve.py") };
    // The first interpreter that exists. The project targets Python 3.11 or newer.
    let pythons = [
        home.join("anaconda3").join("bin").join("python3"),
        PathBuf::from("/opt/homebrew/bin/python3"),
        PathBuf::from("/usr/local/bin/python3"),
    ];
    let python = pythons.iter().find(|p| p.exists()).unwrap_or(&pythons[0]);
    let mut s = Settings {
        python: python.to_string_lossy().into_owned(),
        engine: engine.to_string_lossy().into_owned(),
        cards: project.join("assets").join("cards").to_string_lossy().into_owned(),
        editable: true,
    };
    if let Ok(text) = std::fs::read_to_string(path)
        && let Ok(saved) = serde_json::from_str::<Settings>(&text)
    {
        s = Settings { editable: true, ..saved };
    }
    s.python = env_or("GRANDLINE_PYTHON", PathBuf::from(&s.python));
    s.engine = env_or("GRANDLINE_ENGINE", PathBuf::from(&s.engine));
    s.cards = env_or("GRANDLINE_CARDS", PathBuf::from(&s.cards));
    s
}

// Preserve the previous engine log across restarts so a crash log is not overwritten on reboot.
fn rotate_log(path: &Path) {
    if path.exists() {
        let prev = path.with_file_name("engine.prev.log");
        let _ = std::fs::rename(path, prev);
    }
}

fn spawn_engine(shell: &Shell, engine: &mut Engine) -> Result<(), String> {
    let settings = shell.settings.lock().map_err(|e| e.to_string())?.clone();
    if let Some(dir) = shell.log_path.parent() {
        std::fs::create_dir_all(dir).map_err(|e| e.to_string())?;
    }
    rotate_log(&shell.log_path);
    let log = File::create(&shell.log_path).map_err(|e| e.to_string())?;
    let mut cmd = Command::new(&settings.python);
    cmd.arg("-B").arg(&settings.engine)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::from(log));
    if std::env::var_os("GRANDLINE_SKIP_CHECKS").is_none() {
        cmd.env("GRANDLINE_SKIP_CHECKS", "1");
    }
    let mut child = cmd
        .spawn()
        .map_err(|e| format!("could not start {} {}: {e}", settings.python, settings.engine))?;
    let stdout = child.stdout.take().ok_or("the engine has no stdout")?;
    engine.stdin = child.stdin.take();
    *engine.child.lock().map_err(|e| e.to_string())? = Some(child);
    let sink = engine.sink.clone();
    let child_ref = engine.child.clone();
    let log_name = shell.log_path.to_string_lossy().into_owned();
    std::thread::spawn(move || {
        for line in BufReader::new(stdout).lines() {
            let Ok(line) = line else { break };
            if let Ok(guard) = sink.lock()
                && let Some(ch) = guard.as_ref()
            {
                let _ = ch.send(ShellMsg::Line { line });
            }
        }
        // stdout closed: the engine ended (quit, or a crash the log explains).
        let code = child_ref.lock().ok().and_then(|mut c| c.as_mut().and_then(|c| c.wait().ok())).and_then(|s| s.code());
        if let Ok(guard) = sink.lock()
            && let Some(ch) = guard.as_ref()
        {
            let _ = ch.send(ShellMsg::Exit { code, log: log_name });
        }
    });
    Ok(())
}

// Closing stdin ends serve.py with exit code 0; one that does not end within 2 s is killed.
fn stop_engine(shell: &Shell) {
    let Ok(mut engine) = shell.engine.lock() else { return };
    if let Ok(mut sink) = engine.sink.lock() {
        *sink = None;
    }
    drop(engine.stdin.take());
    let child = engine.child.clone();
    let Ok(mut guard) = child.lock() else { return };
    if let Some(c) = guard.as_mut() {
        let start = Instant::now();
        loop {
            match c.try_wait() {
                Ok(Some(_)) => break,
                Ok(None) if start.elapsed() < Duration::from_secs(2) => std::thread::sleep(Duration::from_millis(20)),
                _ => {
                    let _ = c.kill();
                    let _ = c.wait();
                    break;
                }
            }
        }
    }
    *guard = None;
}

// Stops any open guest TCP connection to a remote host's table.
fn disconnect_table(shell: &Shell) {
    let Ok(mut remote) = shell.remote.lock() else { return };
    if let Ok(mut sink) = remote.sink.lock() {
        *sink = None;
    }
    if let Some(stream) = remote.stream.take() {
        let _ = stream.shutdown(Shutdown::Both);
    }
}

fn parse_host_port(addr: &str, default_port: u16) -> Result<(String, u16), String> {
    let trimmed = addr.trim();
    if trimmed.is_empty() {
        return Err("enter host:port".into());
    }
    let (host, port_str) = if let Some(rest) = trimmed.strip_prefix('[') {
        let (h, after) = rest.split_once(']').ok_or("missing closing ] in IPv6 address")?;
        if after.is_empty() {
            (h, None)
        } else if let Some(p) = after.strip_prefix(':') {
            (h, Some(p))
        } else {
            return Err("expected :port after ]".into());
        }
    } else if let Some((h, p)) = trimmed.rsplit_once(':') {
        (h, Some(p))
    } else {
        (trimmed, None)
    };
    if host.is_empty() {
        return Err("host is empty".into());
    }
    let port = match port_str {
        Some(p) => p.parse::<u16>().map_err(|_| format!("invalid port {p:?}"))?,
        None => default_port,
    };
    if port == 0 {
        return Err("port must be 1..65535".into());
    }
    Ok((host.to_string(), port))
}

#[tauri::command]
fn table_connect(shell: State<'_, Shell>, host: String, port: u16, on_msg: Channel<ShellMsg>) -> Result<(), String> {
    disconnect_table(&shell);
    let (clean_host, clean_port) = parse_host_port(&format!("{host}:{port}"), port)?;
    let stream = TcpStream::connect((clean_host.as_str(), clean_port))
        .map_err(|e| format!("could not connect to {clean_host}:{clean_port}: {e}"))?;
    let reader = stream.try_clone().map_err(|e| e.to_string())?;
    let mut remote = shell.remote.lock().map_err(|e| e.to_string())?;
    *remote.sink.lock().map_err(|e| e.to_string())? = Some(on_msg);
    remote.stream = Some(stream);
    let sink = remote.sink.clone();
    std::thread::spawn(move || {
        for line in BufReader::new(reader).lines() {
            let Ok(line) = line else { break };
            if let Ok(guard) = sink.lock()
                && let Some(ch) = guard.as_ref()
            {
                let _ = ch.send(ShellMsg::Line { line });
            }
        }
        if let Ok(guard) = sink.lock()
            && let Some(ch) = guard.as_ref()
        {
            let _ = ch.send(ShellMsg::Exit { code: None, log: "disconnected from host table".into() });
        }
    });
    Ok(())
}

#[tauri::command]
fn table_send(shell: State<'_, Shell>, line: String) -> Result<(), String> {
    let mut remote = shell.remote.lock().map_err(|e| e.to_string())?;
    let stream = remote.stream.as_mut().ok_or("not connected to a host table")?;
    let one = line.replace('\n', " ");
    stream.write_all(one.as_bytes()).and_then(|_| stream.write_all(b"\n")).and_then(|_| stream.flush()).map_err(|e| e.to_string())
}

#[tauri::command]
fn table_disconnect(shell: State<'_, Shell>) {
    disconnect_table(&shell);
}

#[tauri::command]
fn engine_attach(shell: State<'_, Shell>, on_msg: Channel<ShellMsg>) -> Result<(), String> {
    let mut engine = shell.engine.lock().map_err(|e| e.to_string())?;
    *engine.sink.lock().map_err(|e| e.to_string())? = Some(on_msg);
    // A page reload keeps the running engine; one that has ended (a crash the log explains) is started again.
    let running = engine.child.lock().map_err(|e| e.to_string())?.as_mut().is_some_and(|c| matches!(c.try_wait(), Ok(None)));
    if !running {
        spawn_engine(&shell, &mut engine)?;
    }
    Ok(())
}

#[tauri::command]
fn engine_send(shell: State<'_, Shell>, line: String) -> Result<(), String> {
    let mut engine = shell.engine.lock().map_err(|e| e.to_string())?;
    let stdin = engine.stdin.as_mut().ok_or("the engine is not running")?;
    let one = line.replace('\n', " ");
    stdin.write_all(one.as_bytes()).and_then(|_| stdin.write_all(b"\n")).and_then(|_| stdin.flush()).map_err(|e| e.to_string())
}

#[tauri::command]
fn settings_get(shell: State<'_, Shell>) -> Result<Settings, String> {
    Ok(shell.settings.lock().map_err(|e| e.to_string())?.clone())
}

#[tauri::command]
fn settings_set(shell: State<'_, Shell>, settings: Settings) -> Result<(), String> {
    if let Some(dir) = shell.settings_path.parent() {
        std::fs::create_dir_all(dir).map_err(|e| e.to_string())?;
    }
    let text = serde_json::to_string_pretty(&settings).map_err(|e| e.to_string())?;
    std::fs::write(&shell.settings_path, text).map_err(|e| e.to_string())?;
    *shell.settings.lock().map_err(|e| e.to_string())? = Settings { editable: true, ..settings };
    Ok(())
}

#[tauri::command]
fn run_config(cfg: State<'_, RunConfig>) -> RunConfig {
    cfg.inner().clone()
}

// Writes a scripted run's report (text) or picture (a PNG data URL) into GL_OUT.
#[tauri::command]
fn save_out(cfg: State<'_, RunConfig>, name: String, text: Option<String>, png: Option<String>) -> Result<String, String> {
    use base64::Engine as _;
    let dir = PathBuf::from(cfg.out.as_deref().ok_or("no GL_OUT")?);
    std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    let file = Path::new(&name).file_name().ok_or("bad name")?.to_owned();
    let path = dir.join(file);
    let bytes = match (text, png) {
        (Some(t), _) => t.into_bytes(),
        (None, Some(p)) => base64::engine::general_purpose::STANDARD
            .decode(p.trim_start_matches("data:image/png;base64,"))
            .map_err(|e| e.to_string())?,
        _ => return Err("nothing to save".into()),
    };
    std::fs::write(&path, bytes).map_err(|e| e.to_string())?;
    Ok(path.to_string_lossy().into_owned())
}

// The player's saved decks: one JSON file beside the settings (GRANDLINE_DECKS names another, for scripted
// runs). The page owns its shape; the shell only keeps the text, and refuses text that is not JSON.
fn decks_path(shell: &Shell) -> PathBuf {
    let beside = shell.settings_path.parent().map(|d| d.join("decks.json")).unwrap_or_else(|| PathBuf::from("decks.json"));
    PathBuf::from(env_or("GRANDLINE_DECKS", beside))
}

#[tauri::command]
fn decks_load(shell: State<'_, Shell>) -> Result<String, String> {
    match std::fs::read_to_string(decks_path(&shell)) {
        Ok(text) => Ok(text),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok("[]".into()),
        Err(e) => Err(e.to_string()),
    }
}

#[tauri::command]
fn decks_save(shell: State<'_, Shell>, text: String) -> Result<(), String> {
    serde_json::from_str::<serde_json::Value>(&text).map_err(|e| format!("decks are not JSON: {e}"))?;
    let path = decks_path(&shell);
    if let Some(dir) = path.parent() {
        std::fs::create_dir_all(dir).map_err(|e| e.to_string())?;
    }
    // Written beside the file and renamed over it, so a crash never leaves half a file.
    let part = path.with_extension("json.part");
    std::fs::write(&part, text).map_err(|e| e.to_string())?;
    std::fs::rename(&part, &path).map_err(|e| e.to_string())
}

// Stops the engine so the next attach (the page reloads) starts it with the saved settings.
#[tauri::command]
fn engine_restart(shell: State<'_, Shell>) {
    stop_engine(&shell);
}

// The file names in the card image folder (the page draws a placeholder for a face not listed).
#[tauri::command]
fn card_files(shell: State<'_, Shell>) -> Result<Vec<String>, String> {
    let dir = shell.settings.lock().map_err(|e| e.to_string())?.cards.clone();
    let Ok(entries) = std::fs::read_dir(&dir) else { return Ok(Vec::new()) };
    Ok(entries
        .filter_map(|e| e.ok())
        .filter_map(|e| e.file_name().into_string().ok())
        .filter(|n| n.ends_with(".jpg") || n.ends_with(".png"))
        .collect())
}

// Grows or shrinks the window so the page's viewport is w x h points (on macOS 26 the configured size
// leaves the web view about 32 points short).
#[tauri::command]
fn fit_viewport(window: tauri::WebviewWindow, w: f64, h: f64, seen_w: f64, seen_h: f64) -> Result<(), String> {
    let scale = window.scale_factor().map_err(|e| e.to_string())?;
    let inner = window.inner_size().map_err(|e| e.to_string())?.to_logical::<f64>(scale);
    window
        .set_size(tauri::LogicalSize::new(inner.width + (w - seen_w), inner.height + (h - seen_h)))
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn app_quit(app: AppHandle) {
    stop_engine(&app.state::<Shell>());
    app.exit(0);
}

fn percent_decode(s: &str) -> String {
    let b = s.as_bytes();
    let mut out = Vec::with_capacity(b.len());
    let mut i = 0;
    while i < b.len() {
        if b[i] == b'%'
            && i + 2 < b.len()
            && let Ok(v) = u8::from_str_radix(&s[i + 1..i + 3], 16)
        {
            out.push(v);
            i += 3;
            continue;
        }
        out.push(b[i]);
        i += 1;
    }
    String::from_utf8_lossy(&out).into_owned()
}

fn card_path_safe(path: &str) -> (bool, String) {
    let name = percent_decode(path.trim_start_matches('/'));
    let leaf = name.strip_prefix("thumbs/").unwrap_or(&name);
    let safe = !leaf.is_empty() && !leaf.contains('/') && !leaf.contains('\\') && !leaf.contains("..");
    (safe, name)
}

// An image library can contain full faces without a separate thumbnail cache.
fn card_file(dir: &Path, path: &str) -> Option<PathBuf> {
    let (safe, name) = card_path_safe(path);
    if !safe { return None; }
    let file = dir.join(&name);
    if let Some(leaf) = name.strip_prefix("thumbs/") && !file.is_file() {
        return Some(dir.join(leaf));
    }
    Some(file)
}

fn card_response(app: &AppHandle, path: &str) -> tauri::http::Response<Vec<u8>> {
    let dir = app.state::<Shell>().settings.lock().map(|s| s.cards.clone()).unwrap_or_default();
    let file = card_file(Path::new(&dir), path);
    let builder = tauri::http::Response::builder().header("Access-Control-Allow-Origin", "*");
    match file.and_then(|p| std::fs::read(p).ok()) {
        Some(bytes) => {
            let kind = if path.ends_with(".png") { "image/png" } else { "image/jpeg" };
            builder.status(200).header("Content-Type", kind).body(bytes)
        }
        _ => builder.status(404).header("Content-Type", "text/plain").body(b"no such card picture".to_vec()),
    }
    .unwrap_or_else(|_| tauri::http::Response::new(Vec::new()))
}

// Only a server started by this application can supply its navigation target.
#[tauri::command]
async fn desktop_start(app: AppHandle) -> Result<Option<String>, String> {
    if std::env::args().any(|a| a == "--classic") || std::env::var_os("GL_TOUR").is_some()
        || std::env::var_os("GL_AUTOPLAY").is_some() {
        return Ok(None);
    }
    tauri::async_runtime::spawn_blocking(move || {
        let shell = app.state::<Shell>();
        let desktop = app.state::<Desktop>();
        let settings = shell.settings.lock().map_err(|e| e.to_string())?.clone();
        let root = app.path().resource_dir().map_err(|e| e.to_string())?;
        let script = root.join("browser/desktop.py");
        let script = if script.is_file() { script } else {
            Path::new(env!("CARGO_MANIFEST_DIR")).join("../../browser/desktop.py")
        };
        let dir = app.path().app_log_dir().map_err(|e| e.to_string())?;
        std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
        let path = dir.join("desktop.log");
        let log = File::create(&path).map_err(|e| e.to_string())?;
        let mut child = Command::new(&settings.python)
            .args(["-B", "-u"]).arg(&script)
            .env("GRANDLINE_CARDS", &settings.cards)
            .env("GRANDLINE_DECKS", decks_path(&shell))
            .stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::from(log))
            .spawn().map_err(|e| format!("Could not start {}: {e}", settings.python))?;
        let stdout = child.stdout.take().ok_or("Missing desktop output")?;
        let (tx, rx) = std::sync::mpsc::channel();
        std::thread::spawn(move || {
            let mut line = String::new();
            let _ = BufReader::new(stdout).read_line(&mut line);
            let _ = tx.send(line);
        });
        let port = rx.recv_timeout(Duration::from_secs(25)).ok()
            .and_then(|s| s.trim().parse::<u16>().ok()).filter(|n| *n > 0);
        if let Some(port) = port {
            *desktop.child.lock().map_err(|e| e.to_string())? = Some(child);
            Ok(Some(format!("http://127.0.0.1:{port}/")))
        } else {
            let _ = child.kill();
            let _ = child.wait();
            Err(format!("Could not start the local table. See {}", path.display()))
        }
    }).await.map_err(|e| e.to_string())?
}

fn main() {
    let autoplay = std::env::var("GL_AUTOPLAY").ok().and_then(|v| v.parse::<u32>().ok());
    let out = std::env::var("GL_OUT").ok().filter(|s| !s.is_empty());
    let seed = std::env::var("GL_SEED").ok().and_then(|v| v.parse::<u64>().ok());
    let tour = std::env::var("GL_TOUR").map(|v| v == "1").unwrap_or(false);
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_macos_fps::init())
        .register_asynchronous_uri_scheme_protocol("cards", |ctx, request, responder| {
            let app = ctx.app_handle().clone();
            let path = request.uri().path().to_string();
            std::thread::spawn(move || responder.respond(card_response(&app, &path)));
        })
        .setup(move |app| {
            let home = app.path().home_dir()?;
            let settings_path = app.path().app_config_dir()?.join("settings.json");
            let log_path = app.path().app_log_dir()?.join("engine.log");
            let mut settings = load_settings(&home, &settings_path);
            let resources = app.path().resource_dir()?;
            let runtime = resources.join("runtime/bin/python3.11");
            let engine = resources.join("engine/serve.py");
            if runtime.is_file() && std::env::var_os("GRANDLINE_PYTHON").is_none() {
                settings.python = runtime.to_string_lossy().into_owned();
            }
            if engine.is_file() && std::env::var_os("GRANDLINE_ENGINE").is_none()
                && (!settings_path.exists() || !Path::new(&settings.engine).is_file()) {
                settings.engine = engine.to_string_lossy().into_owned();
            }
            app.manage(Desktop { child: Mutex::new(None) });
            app.manage(Shell {
                engine: Mutex::new(Engine::default()),
                remote: Mutex::new(RemoteTable::default()),
                settings: Mutex::new(settings),
                settings_path,
                log_path,
            });
            app.manage(RunConfig { autoplay, out: out.clone(), seed, tour });
            if let Some(w) = app.get_webview_window("main") {
                let _ = w.set_size(tauri::LogicalSize::new(1440.0, 900.0));
                let _ = w.center();
                // A scripted run keeps its window above others: WebKit stops animation frames for a covered window.
                if autoplay.is_some() || tour {
                    let _ = w.set_always_on_top(true);
                    let _ = w.set_focus();
                }
            }
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            engine_attach, engine_send, table_connect, table_send, table_disconnect, settings_get, settings_set, run_config, save_out, fit_viewport, card_files, engine_restart, app_quit,
            desktop_start, decks_load, decks_save
        ])
        .build(tauri::generate_context!())
        .expect("error while building Grandline");
    app.run(|handle, event| {
        if let RunEvent::Exit = event {
            handle.state::<Desktop>().stop();
            disconnect_table(&handle.state::<Shell>());
            stop_engine(&handle.state::<Shell>());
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

    #[test]
    fn percent_decode_handles_hex_and_invalid_escapes() {
        assert_eq!(percent_decode("ST01-001.jpg"), "ST01-001.jpg");
        assert_eq!(percent_decode("thumbs%2FST01-001.jpg"), "thumbs/ST01-001.jpg");
        assert_eq!(percent_decode("bad%ZZname%2"), "bad%ZZname%2");
    }

    #[test]
    fn card_path_safe_blocks_traversal_and_allows_cards_and_thumbs() {
        assert_eq!(card_path_safe("/ST01-001.jpg"), (true, "ST01-001.jpg".into()));
        assert_eq!(card_path_safe("/thumbs/ST01-001.jpg"), (true, "thumbs/ST01-001.jpg".into()));
        assert!(!card_path_safe("/../etc/passwd").0);
        assert!(!card_path_safe("/%2e%2e/secret.jpg").0);
        assert!(!card_path_safe("/thumbs/nested/a.jpg").0);
        assert!(!card_path_safe("/thumbs/").0);
        assert!(!card_path_safe("/").0);
        assert!(!card_path_safe("/a\\b.jpg").0);
    }

    #[test]
    fn thumbnail_prefers_cache_and_falls_back_to_face() {
        let dir = temp_dir("thumbs");
        let request = "/thumbs/ST01-001.jpg";
        let face = dir.join("ST01-001.jpg");
        std::fs::write(&face, b"full").unwrap();
        assert_eq!(card_file(&dir, request), Some(face));
        std::fs::create_dir(dir.join("thumbs")).unwrap();
        let thumb = dir.join("thumbs/ST01-001.jpg");
        std::fs::write(&thumb, b"small").unwrap();
        assert_eq!(card_file(&dir, request), Some(thumb));
        assert!(card_file(&dir, "/thumbs/nested/card.jpg").is_none());
        std::fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn rotate_log_preserves_previous_session_log() {
        let dir = temp_dir("log");
        let log = dir.join("engine.log");
        let prev = dir.join("engine.prev.log");
        rotate_log(&log);
        assert!(!prev.exists());
        std::fs::write(&log, "crash line 1\n").unwrap();
        rotate_log(&log);
        assert!(!log.exists());
        assert_eq!(std::fs::read_to_string(&prev).unwrap(), "crash line 1\n");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn load_settings_reads_saved_file_and_falls_back_cleanly() {
        let dir = temp_dir("settings");
        let saved_path = dir.join("settings.json");
        let project = dir.join("grandline-game");
        let original = project.join("engine/serve.py");
        let release = project.join("release/engine/serve.py");
        std::fs::create_dir_all(original.parent().unwrap()).unwrap();
        std::fs::write(&original, "").unwrap();
        assert_eq!(Path::new(&load_settings(&dir, &saved_path).engine), original);
        std::fs::create_dir_all(release.parent().unwrap()).unwrap();
        std::fs::write(&release, "").unwrap();
        let default_s = load_settings(&dir, &saved_path);
        assert!(default_s.editable);
        assert_eq!(Path::new(&default_s.engine), release);

        let custom = Settings {
            python: "/custom/python3".into(),
            engine: "/custom/serve.py".into(),
            cards: "/custom/cards".into(),
            editable: false,
        };
        std::fs::write(&saved_path, serde_json::to_string(&custom).unwrap()).unwrap();
        let loaded = load_settings(&dir, &saved_path);
        assert!(loaded.editable);
        assert_eq!(loaded.python, "/custom/python3");
        assert_eq!(loaded.engine, "/custom/serve.py");
        assert_eq!(loaded.cards, "/custom/cards");

        // Corrupt JSON falls back to defaults without panicking
        std::fs::write(&saved_path, "{broken json").unwrap();
        let fallback = load_settings(&dir, &saved_path);
        assert!(fallback.engine.ends_with("serve.py"));
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn parse_host_port_accepts_ipv4_hostname_ipv6_and_rejects_bad_input() {
        assert_eq!(parse_host_port("127.0.0.1:1432", 1432), Ok(("127.0.0.1".into(), 1432)));
        assert_eq!(parse_host_port("imac.local", 1432), Ok(("imac.local".into(), 1432)));
        assert_eq!(parse_host_port("[::1]:5555", 1432), Ok(("::1".into(), 5555)));
        assert!(parse_host_port("", 1432).is_err());
        assert!(parse_host_port("127.0.0.1:0", 1432).is_err());
        assert!(parse_host_port("127.0.0.1:99999", 1432).is_err());
        assert!(parse_host_port(":1432", 1432).is_err());
    }
}
