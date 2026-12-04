// AK Growth Studio desktop shell.
//
// Responsibilities (the agents themselves live in the Python backend sidecar):
//   * start the local backend service (sidecar) if it is not already running (e.g. as an OS login service)
//   * system tray / macOS menu bar: Open dashboard, status, Start / Stop / Restart service, Start at login, Quit
//   * closing the window hides it - background work continues while the computer is on
//   * single instance
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use tauri::menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::TrayIconBuilder;
use tauri::{AppHandle, Manager, WebviewUrl, WebviewWindowBuilder, WindowEvent};
use tauri_plugin_autostart::{MacosLauncher, ManagerExt};
use tauri_plugin_shell::process::{CommandChild, CommandEvent};
use tauri_plugin_shell::ShellExt;

enum Child {
    Sidecar(CommandChild),
    Runtime(std::process::Child),
}
struct Backend(Mutex<Option<Child>>);

// The owner pressed Stop/Quit: don't bring the service back on our own.
static STOPPING: AtomicBool = AtomicBool::new(false);
// When the current service process was started (it may need a few minutes on first start).
static STARTED_AT: Mutex<Option<Instant>> = Mutex::new(None);
// Automatic restarts in the last 10 minutes (stop retrying if the service keeps dying).
static RESTARTS: Mutex<Vec<Instant>> = Mutex::new(Vec::new());

fn may_auto_restart() -> bool {
    let mut r = RESTARTS.lock().unwrap();
    r.retain(|t| t.elapsed() < Duration::from_secs(600));
    if r.len() >= 5 {
        return false;
    }
    r.push(Instant::now());
    true
}

/// Installer layout: <install dir>/runtime/python/{pythonw.exe|bin/python3} + runtime/ffmpeg.
/// Used when present (Windows installer); otherwise the PyInstaller sidecar is used.
fn bundled_runtime() -> Option<(PathBuf, PathBuf)> {
    let dir = std::env::current_exe().ok()?.parent()?.to_path_buf();
    let rt = dir.join("runtime");
    let py = if cfg!(windows) { rt.join("python").join("pythonw.exe") } else { rt.join("python").join("bin").join("python3") };
    if py.exists() { Some((py, rt)) } else { None }
}

/// Build edition: unset = the main app; "2" = a second, fully separate copy for another Instagram account
/// (own data folder, own database and keys, own default port, own app identity - both can run side by side).
const EDITION: Option<&str> = option_env!("AKGS_EDITION");

fn dir_name() -> &'static str {
    match EDITION { Some("2") => "AKGrowthStudio2", _ => "AKGrowthStudio" }
}

fn default_port() -> u16 {
    match EDITION { Some("2") => 8780, _ => 8765 }
}

fn data_dir() -> PathBuf {
    if let Ok(d) = std::env::var("AKGS_DATA_DIR") {
        return PathBuf::from(d);
    }
    #[cfg(target_os = "windows")]
    {
        return dirs::data_local_dir().unwrap_or_default().join(dir_name());
    }
    #[cfg(target_os = "macos")]
    {
        return dirs::home_dir().unwrap_or_default().join("Library/Application Support").join(dir_name());
    }
    #[allow(unreachable_code)]
    dirs::data_dir().unwrap_or_default().join(dir_name().to_lowercase())
}

/// Port + scheme from the backend's bootstrap config (config.json), defaults 8765/http.
fn endpoint() -> (u16, &'static str) {
    let cfg = std::fs::read_to_string(data_dir().join("config.json")).ok();
    let v: serde_json::Value = cfg.and_then(|s| serde_json::from_str(&s).ok()).unwrap_or(serde_json::Value::Null);
    let port = v.get("port").and_then(|p| p.as_u64()).unwrap_or(default_port() as u64) as u16;
    let https = v.get("https_enabled").and_then(|p| p.as_bool()).unwrap_or(false);
    (port, if https { "https" } else { "http" })
}

#[derive(PartialEq)]
enum PortOwner { Free, Akgs, Other }

/// Who answers on this port? Windows owner report: MediaVault also uses 8765, and the AK Growth Studio window
/// showed MediaVault under this app's name, because an open port was taken as "our service is running".
fn port_owner(port: u16, scheme: &str) -> PortOwner {
    let addr = SocketAddr::from(([127, 0, 0, 1], port));
    let mut s = match TcpStream::connect_timeout(&addr, Duration::from_millis(400)) {
        Ok(s) => s,
        Err(_) => return PortOwner::Free,
    };
    if scheme == "https" {
        return PortOwner::Akgs; // only we switch our own port to https
    }
    let _ = s.set_read_timeout(Some(Duration::from_secs(5)));
    let _ = s.set_write_timeout(Some(Duration::from_secs(3)));
    if s.write_all(b"GET /api/ping HTTP/1.0\r\nHost: 127.0.0.1\r\n\r\n").is_err() {
        return PortOwner::Other;
    }
    let mut body = Vec::new();
    let mut buf = [0u8; 1024];
    while body.len() < 8192 {
        match s.read(&mut buf) {
            Ok(0) | Err(_) => break,
            Ok(n) => body.extend_from_slice(&buf[..n]),
        }
    }
    let txt = String::from_utf8_lossy(&body);
    let marker = match EDITION { Some("2") => "Growth Studio 2", _ => "AK Growth Studio" };
    if txt.contains(marker) {
        PortOwner::Akgs
    } else if body.is_empty() {
        PortOwner::Akgs // ours, busy starting up (accepts but has not answered yet)
    } else {
        PortOwner::Other
    }
}

fn backend_up() -> bool {
    let (port, scheme) = endpoint();
    port_owner(port, scheme) == PortOwner::Akgs
}

/// Another program holds our port: move AK Growth Studio to the first free port and remember it in config.json
/// (the service reads its port from there, and so does this shell).
fn move_off_taken_port() {
    let (port, scheme) = endpoint();
    if port_owner(port, scheme) != PortOwner::Other {
        return;
    }
    let path = data_dir().join("config.json");
    let mut v: serde_json::Value = std::fs::read_to_string(&path).ok()
        .and_then(|s| serde_json::from_str(&s).ok()).unwrap_or_else(|| serde_json::json!({}));
    for p in 8766u16..8800 {
        if port_owner(p, "http") == PortOwner::Free {
            v["port"] = serde_json::json!(p);
            let _ = std::fs::create_dir_all(data_dir());
            let _ = std::fs::write(&path, serde_json::to_string_pretty(&v).unwrap_or_default());
            return;
        }
    }
}

/// A real answer from the service (/api/ping), not just an open port: a stuck process still accepts connections.
fn backend_healthy() -> bool {
    let (port, scheme) = endpoint();
    if scheme == "https" {
        return backend_up();
    }
    let addr = SocketAddr::from(([127, 0, 0, 1], port));
    let mut s = match TcpStream::connect_timeout(&addr, Duration::from_millis(800)) {
        Ok(s) => s,
        Err(_) => return false,
    };
    let _ = s.set_read_timeout(Some(Duration::from_secs(10)));
    let _ = s.set_write_timeout(Some(Duration::from_secs(5)));
    if s.write_all(b"GET /api/ping HTTP/1.0\r\nHost: 127.0.0.1\r\n\r\n").is_err() {
        return false;
    }
    let mut buf = [0u8; 16];
    match s.read(&mut buf) {
        Ok(n) if n >= 12 => buf.starts_with(b"HTTP/1.") && &buf[9..12] == b"200",
        _ => false,
    }
}

fn start_backend(app: &AppHandle) -> Result<(), String> {
    STOPPING.store(false, Ordering::SeqCst);
    if backend_up() {
        return Ok(()); // already running (OS service or previous instance)
    }
    move_off_taken_port();
    *STARTED_AT.lock().unwrap() = Some(Instant::now());
    if let Some((py, rt)) = bundled_runtime() {
        let ext = if cfg!(windows) { ".exe" } else { "" };
        let mut cmd = std::process::Command::new(&py);
        cmd.args(["-m", "akgs.main", "serve"])
            .env("AKGS_FFMPEG", rt.join("ffmpeg").join(format!("ffmpeg{ext}")))
            .env("AKGS_FFPROBE", rt.join("ffmpeg").join(format!("ffprobe{ext}")))
            .env("PYTHONUTF8", "1")
            .env("AKGS_DATA_DIR", data_dir())
            .env("AKGS_EDITION", EDITION.unwrap_or("1"))
            .env("AKGS_PORT", endpoint().0.to_string())
            .stdout(std::process::Stdio::null())
            .stderr(std::process::Stdio::null());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
        }
        let child = cmd.spawn().map_err(|e| e.to_string())?;
        *app.state::<Backend>().0.lock().unwrap() = Some(Child::Runtime(child));
        return Ok(());
    }
    let cmd = app.shell().sidecar("akgs-server").map_err(|e| e.to_string())?.args(["serve"])
        .env("AKGS_DATA_DIR", data_dir().to_string_lossy().to_string())
        .env("AKGS_EDITION", EDITION.unwrap_or("1"))
        .env("AKGS_PORT", endpoint().0.to_string());
    let (mut rx, child) = cmd.spawn().map_err(|e| e.to_string())?;
    *app.state::<Backend>().0.lock().unwrap() = Some(Child::Sidecar(child));
    // If the service process ends by itself (a crash), start it again - unless the owner stopped it.
    let handle = app.clone();
    tauri::async_runtime::spawn(async move {
        while let Some(ev) = rx.recv().await {
            if let CommandEvent::Terminated(_) = ev {
                handle.state::<Backend>().0.lock().unwrap().take();
                if !STOPPING.load(Ordering::SeqCst) && may_auto_restart() {
                    std::thread::spawn(move || {
                        std::thread::sleep(Duration::from_secs(3));
                        if !STOPPING.load(Ordering::SeqCst) {
                            let _ = start_backend(&handle);
                        }
                    });
                }
                break;
            }
        }
    });
    Ok(())
}

/// Every 15 s: if the service has not answered for about 2 minutes (after its start-up time), restart it.
fn spawn_watchdog(app: AppHandle) {
    std::thread::spawn(move || {
        let mut bad = 0u32;
        loop {
            std::thread::sleep(Duration::from_secs(15));
            if STOPPING.load(Ordering::SeqCst) || backend_healthy() {
                bad = 0;
                continue;
            }
            let started: Option<Instant> = *STARTED_AT.lock().unwrap();
            let starting = started.map(|t| t.elapsed() < Duration::from_secs(300)).unwrap_or(false);
            if starting {
                continue;
            }
            bad += 1;
            if bad < 8 {
                continue;
            }
            bad = 0;
            let owned = app.state::<Backend>().0.lock().unwrap().take();
            match owned {
                // killing the sidecar fires Terminated, and that handler starts it again
                Some(Child::Sidecar(c)) => { let _ = c.kill(); }
                Some(Child::Runtime(mut c)) => {
                    let _ = c.kill();
                    let _ = c.wait();
                    if may_auto_restart() { let _ = start_backend(&app); }
                }
                None => {
                    if !backend_up() && may_auto_restart() { let _ = start_backend(&app); }
                }
            }
        }
    });
}

fn stop_backend(app: &AppHandle) {
    STOPPING.store(true, Ordering::SeqCst);
    match app.state::<Backend>().0.lock().unwrap().take() {
        Some(Child::Sidecar(c)) => { let _ = c.kill(); }
        Some(Child::Runtime(mut c)) => { let _ = c.kill(); let _ = c.wait(); }
        None => {}
    }
}

fn wait_for_backend(seconds: u64) -> bool {
    for _ in 0..(seconds * 4) {
        if backend_up() {
            return true;
        }
        std::thread::sleep(Duration::from_millis(250));
    }
    false
}

// The dashboard is a web page served by the local service. Links to other sites (Facebook sign-in, Meta docs,
// window.open, target=_blank) do nothing inside a webview, so send them to the person's normal browser.
const EXTERNAL_LINKS_JS: &str = r#"(function () {
  function ext(u) {
    try { var x = new URL(u, location.href);
      return /^https?:$/.test(x.protocol) && !/^(127\.0\.0\.1|localhost|tauri\.localhost|\[::1\])$/.test(x.hostname);
    } catch (e) { return false; }
  }
  var open0 = window.open;
  window.open = function (u) {
    if (u && ext(u)) { location.href = new URL(u, location.href).href; return null; }
    return open0.apply(window, arguments);
  };
  document.addEventListener("click", function (e) {
    var a = e.target && e.target.closest ? e.target.closest("a[href]") : null;
    if (a && ext(a.href)) { e.preventDefault(); location.href = a.href; }
  }, true);
})();"#;

fn is_local_url(u: &tauri::Url) -> bool {
    matches!(u.scheme(), "tauri" | "asset" | "about" | "data" | "blob")
        || matches!(u.host_str(), Some("127.0.0.1") | Some("localhost") | Some("tauri.localhost") | Some("ipc.localhost") | Some("[::1]"))
}

fn open_in_browser(app: &AppHandle, url: &str) {
    #[allow(deprecated)]
    let opened = app.shell().open(url.to_string(), None);
    if opened.is_ok() {
        return;
    }
    #[cfg(target_os = "macos")]
    let _ = std::process::Command::new("open").arg(url).spawn();
    #[cfg(target_os = "windows")]
    let _ = std::process::Command::new("rundll32").args(["url.dll,FileProtocolHandler", url]).spawn();
    #[cfg(all(unix, not(target_os = "macos")))]
    let _ = std::process::Command::new("xdg-open").arg(url).spawn();
}

fn show_dashboard(app: &AppHandle) {
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.show();
        let _ = w.set_focus();
        return;
    }
    let (port, scheme) = endpoint();
    let url = format!("{scheme}://127.0.0.1:{port}/");
    // Open the window at once. While the service is still starting, show the bundled "Starting…" page
    // (desktop/placeholder/index.html) and switch to the dashboard as soon as it answers.
    let up = backend_up();
    let target = if up { WebviewUrl::External(url.parse().unwrap()) } else { WebviewUrl::App("index.html".into()) };
    let nav_app = app.clone();
    let built = WebviewWindowBuilder::new(app, "main", target)
        .title(match EDITION { Some("2") => "Growth Studio 2", _ => "AK Growth Studio" })
        .inner_size(1360.0, 860.0)
        .min_inner_size(380.0, 600.0)
        .initialization_script(EXTERNAL_LINKS_JS)
        .on_navigation(move |u| {
            if is_local_url(u) {
                return true;
            }
            open_in_browser(&nav_app, u.as_str());
            false
        })
        .build();
    match built {
        Ok(w) => {
            if !up {
                std::thread::spawn(move || {
                    if wait_for_backend(600) {
                        if let Ok(u) = url.parse::<tauri::Url>() {
                            let _ = w.navigate(u);
                        }
                    } else {
                        let _ = w.eval("window.akgsFailed && window.akgsFailed()");
                    }
                });
            }
        }
        Err(_) => {
            // e.g. WebView2 runtime missing on an old Windows 10 install: use the default browser instead
            #[allow(deprecated)]
            let _ = app.shell().open(url, None);
        }
    }
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| show_dashboard(app)))
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_autostart::init(MacosLauncher::LaunchAgent, Some(vec!["--background"])))
        .manage(Backend(Mutex::new(None)))
        .setup(|app| {
            let handle = app.handle().clone();
            if let Err(e) = start_backend(&handle) {
                eprintln!("could not start backend: {e}");
            }
            spawn_watchdog(handle.clone());
            let open = MenuItem::with_id(app, "open", "Open dashboard", true, None::<&str>)?;
            let status = MenuItem::with_id(app, "status", "Status: starting…", false, None::<&str>)?;
            let start = MenuItem::with_id(app, "start", "Start service", true, None::<&str>)?;
            let stop = MenuItem::with_id(app, "stop", "Stop service", true, None::<&str>)?;
            let restart = MenuItem::with_id(app, "restart", "Restart service", true, None::<&str>)?;
            let autostart_on = app.autolaunch().is_enabled().unwrap_or(false);
            let login = CheckMenuItem::with_id(app, "login", "Start at login", true, autostart_on, None::<&str>)?;
            let quit = MenuItem::with_id(app, "quit", "Quit (stops background agents)", true, None::<&str>)?;
            let sep = PredefinedMenuItem::separator(app)?;
            let menu = Menu::with_items(app, &[&open, &status, &sep, &start, &stop, &restart, &login, &sep, &quit])?;
            let status_item = status.clone();
            let login_item = login.clone();
            TrayIconBuilder::with_id("tray")
                .icon(app.default_window_icon().unwrap().clone())
                .tooltip(match EDITION { Some("2") => "Growth Studio 2", _ => "AK Growth Studio" })
                .menu(&menu)
                .on_menu_event(move |app, event| match event.id.as_ref() {
                    "open" => show_dashboard(app),
                    "start" => { let _ = start_backend(app); }
                    "stop" => stop_backend(app),
                    "restart" => { stop_backend(app); std::thread::sleep(Duration::from_millis(800)); let _ = start_backend(app); }
                    "login" => {
                        let al = app.autolaunch();
                        let on = al.is_enabled().unwrap_or(false);
                        let _ = if on { al.disable() } else { al.enable() };
                        let _ = login_item.set_checked(!on);
                    }
                    "quit" => { stop_backend(app); app.exit(0); }
                    _ => {}
                })
                .build(app)?;
            // keep the tray status line honest
            std::thread::spawn(move || loop {
                let txt = if backend_up() { "Status: running" } else { "Status: stopped" };
                let _ = status_item.set_text(txt);
                std::thread::sleep(Duration::from_secs(5));
            });
            let background = std::env::args().any(|a| a == "--background");
            if !background {
                show_dashboard(&handle);
            }
            Ok(())
        })
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                // Hide instead of quitting: agents keep working in the background.
                api.prevent_close();
                let _ = window.hide();
            }
        })
        .build(tauri::generate_context!())
        .expect("error while building AK Growth Studio")
        .run(|app, event| {
            if let tauri::RunEvent::ExitRequested { api, code, .. } = &event {
                if code.is_none() {
                    api.prevent_exit(); // last window hidden -> stay in tray
                }
            }
            if let tauri::RunEvent::Exit = event {
                stop_backend(app);
            }
        });
}
