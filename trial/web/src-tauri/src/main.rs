// Shell for the web candidate: one window, two commands (run config, write JSON and quit).
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use serde::Serialize;
use std::time::{SystemTime, UNIX_EPOCH};
use tauri::Manager;

#[derive(Serialize, Clone)]
struct RunConfig {
    bench: bool,
    out: Option<String>,
    probe: Option<String>,
    shot: Option<String>,
    shot_at_ms: f64,
    diag: Option<String>,
    display_hz: f64,
    process_start_epoch_ms: f64,
}

#[tauri::command]
fn run_config(state: tauri::State<'_, RunConfig>) -> RunConfig {
    state.inner().clone()
}

#[tauri::command]
fn finish(app: tauri::AppHandle, path: String, json: String) -> Result<(), String> {
    let path = std::path::PathBuf::from(path);
    if let Some(dir) = path.parent() {
        std::fs::create_dir_all(dir).map_err(|e| e.to_string())?;
    }
    std::fs::write(&path, json).map_err(|e| e.to_string())?;
    app.exit(0);
    Ok(())
}

// Writes a side file (bench diagnostics) without quitting.
#[tauri::command]
fn save(path: String, json: String) -> Result<(), String> {
    std::fs::write(path, json).map_err(|e| e.to_string())
}

// Grows or shrinks the window so the page's viewport is exactly w x h points
// (on macOS 26 the configured size leaves the web view 32 points short).
#[tauri::command]
fn fit_viewport(window: tauri::WebviewWindow, w: f64, h: f64, seen_w: f64, seen_h: f64) -> Result<(), String> {
    let scale = window.scale_factor().map_err(|e| e.to_string())?;
    let inner = window.inner_size().map_err(|e| e.to_string())?.to_logical::<f64>(scale);
    window
        .set_size(tauri::LogicalSize::new(inner.width + (w - seen_w), inner.height + (h - seen_h)))
        .map_err(|e| e.to_string())
}

// Writes a PNG of the rendered table (data URL body from the page); quits when asked.
#[tauri::command]
fn save_png(app: tauri::AppHandle, path: String, b64: String, quit: bool) -> Result<(), String> {
    use base64::Engine;
    let bytes = base64::engine::general_purpose::STANDARD
        .decode(b64.trim_start_matches("data:image/png;base64,"))
        .map_err(|e| e.to_string())?;
    std::fs::write(path, bytes).map_err(|e| e.to_string())?;
    if quit {
        app.exit(0);
    }
    Ok(())
}

fn now_epoch_ms() -> f64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs_f64() * 1000.0)
        .unwrap_or(0.0)
}

// Kernel's record of when this process started (before dyld), in epoch ms.
#[cfg(target_os = "macos")]
fn process_start_epoch_ms() -> f64 {
    let mut info: libc::proc_bsdinfo = unsafe { std::mem::zeroed() };
    let size = std::mem::size_of::<libc::proc_bsdinfo>() as libc::c_int;
    let got = unsafe {
        libc::proc_pidinfo(
            libc::getpid(),
            libc::PROC_PIDTBSDINFO,
            0,
            &mut info as *mut _ as *mut libc::c_void,
            size,
        )
    };
    if got == size {
        info.pbi_start_tvsec as f64 * 1000.0 + info.pbi_start_tvusec as f64 / 1000.0
    } else {
        now_epoch_ms()
    }
}

#[cfg(not(target_os = "macos"))]
fn process_start_epoch_ms() -> f64 {
    now_epoch_ms()
}

#[cfg(target_os = "macos")]
fn display_hz() -> f64 {
    use objc2::MainThreadMarker;
    use objc2_app_kit::NSScreen;
    let Some(mtm) = MainThreadMarker::new() else {
        return 0.0;
    };
    NSScreen::mainScreen(mtm)
        .map(|s| s.maximumFramesPerSecond() as f64)
        .unwrap_or(0.0)
}

#[cfg(not(target_os = "macos"))]
fn display_hz() -> f64 {
    0.0
}

fn main() {
    let start = process_start_epoch_ms();
    let bench = std::env::var("GL_BENCH").is_ok_and(|v| v == "1");
    let out = std::env::var("GL_OUT").ok().filter(|s| !s.is_empty());
    let probe = std::env::var("GL_PROBE").ok().filter(|s| !s.is_empty());
    let shot = std::env::var("GL_SHOT").ok().filter(|s| !s.is_empty());
    let shot_at_ms = std::env::var("GL_SHOT_AT")
        .ok()
        .and_then(|s| s.parse::<f64>().ok())
        .unwrap_or(-1.0);
    let diag = std::env::var("GL_DIAG").ok().filter(|s| !s.is_empty());
    let mut builder = tauri::Builder::default();
    if !diag.as_deref().is_some_and(|d| d.split(',').any(|o| o.trim() == "nofps")) {
        builder = builder.plugin(tauri_plugin_macos_fps::init());
    }
    builder
        .setup(move |app| {
            // The content area is the 1440 x 900 points the layout is drawn for.
            if let Some(w) = app.get_webview_window("main") {
                let _ = w.set_size(tauri::LogicalSize::new(1440.0, 900.0));
                let _ = w.center();
            }
            // Scripted runs keep the window above others: WebKit stops rAF for an occluded window,
            // and this Mac's display is shared with other work. Rendering settings are unchanged.
            if bench || probe.is_some() || shot.is_some() {
                if let Some(w) = app.get_webview_window("main") {
                    let _ = w.set_always_on_top(true);
                    let _ = w.set_focus();
                }
            }
            app.manage(RunConfig {
                bench,
                out,
                probe,
                shot,
                shot_at_ms,
                diag,
                display_hz: display_hz(),
                process_start_epoch_ms: start,
            });
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![run_config, finish, save, fit_viewport, save_png])
        .run(tauri::generate_context!())
        .expect("error while running the Grandline trial");
}
