// AK Growth Studio desktop shell.
//
// Responsibilities (the agents themselves live in the Python backend sidecar):
//   * start the local backend service (sidecar) if it is not already running (e.g. as an OS login service)
//   * system tray / macOS menu bar: Open dashboard, status, Start / Stop / Restart service, Start at login, Quit
//   * closing the window hides it - background work continues while the computer is on
//   * single instance
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::net::{SocketAddr, TcpStream};
use std::path::PathBuf;
use std::sync::Mutex;
use std::time::Duration;

use tauri::menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::TrayIconBuilder;
use tauri::{AppHandle, Manager, WebviewUrl, WebviewWindowBuilder, WindowEvent};
use tauri_plugin_autostart::{MacosLauncher, ManagerExt};
use tauri_plugin_shell::process::CommandChild;
use tauri_plugin_shell::ShellExt;

enum Child {
    Sidecar(CommandChild),
    Runtime(std::process::Child),
}
struct Backend(Mutex<Option<Child>>);

/// Installer layout: <install dir>/runtime/python/{pythonw.exe|bin/python3} + runtime/ffmpeg.
/// Used when present (Windows installer); otherwise the PyInstaller sidecar is used.
fn bundled_runtime() -> Option<(PathBuf, PathBuf)> {
    let dir = std::env::current_exe().ok()?.parent()?.to_path_buf();
    let rt = dir.join("runtime");
    let py = if cfg!(windows) { rt.join("python").join("pythonw.exe") } else { rt.join("python").join("bin").join("python3") };
    if py.exists() { Some((py, rt)) } else { None }
}

fn data_dir() -> PathBuf {
    if let Ok(d) = std::env::var("AKGS_DATA_DIR") {
        return PathBuf::from(d);
    }
    #[cfg(target_os = "windows")]
    {
        return dirs::data_local_dir().unwrap_or_default().join("AKGrowthStudio");
    }
    #[cfg(target_os = "macos")]
    {
        return dirs::home_dir().unwrap_or_default().join("Library/Application Support/AKGrowthStudio");
    }
    #[allow(unreachable_code)]
    dirs::data_dir().unwrap_or_default().join("ak-growth-studio")
}

/// Port + scheme from the backend's bootstrap config (config.json), defaults 8765/http.
fn endpoint() -> (u16, &'static str) {
    let cfg = std::fs::read_to_string(data_dir().join("config.json")).ok();
    let v: serde_json::Value = cfg.and_then(|s| serde_json::from_str(&s).ok()).unwrap_or(serde_json::Value::Null);
    let port = v.get("port").and_then(|p| p.as_u64()).unwrap_or(8765) as u16;
    let https = v.get("https_enabled").and_then(|p| p.as_bool()).unwrap_or(false);
    (port, if https { "https" } else { "http" })
}

fn backend_up() -> bool {
    let (port, _) = endpoint();
    let addr = SocketAddr::from(([127, 0, 0, 1], port));
    TcpStream::connect_timeout(&addr, Duration::from_millis(400)).is_ok()
}

fn start_backend(app: &AppHandle) -> Result<(), String> {
    if backend_up() {
        return Ok(()); // already running (OS service or previous instance)
    }
    if let Some((py, rt)) = bundled_runtime() {
        let ext = if cfg!(windows) { ".exe" } else { "" };
        let mut cmd = std::process::Command::new(&py);
        cmd.args(["-m", "akgs.main", "serve"])
            .env("AKGS_FFMPEG", rt.join("ffmpeg").join(format!("ffmpeg{ext}")))
            .env("AKGS_FFPROBE", rt.join("ffmpeg").join(format!("ffprobe{ext}")))
            .env("PYTHONUTF8", "1")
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
    let cmd = app.shell().sidecar("akgs-server").map_err(|e| e.to_string())?.args(["serve"]);
    let (_rx, child) = cmd.spawn().map_err(|e| e.to_string())?;
    *app.state::<Backend>().0.lock().unwrap() = Some(Child::Sidecar(child));
    Ok(())
}

fn stop_backend(app: &AppHandle) {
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
        .title("AK Growth Studio")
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
                    if wait_for_backend(300) {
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
                .tooltip("AK Growth Studio")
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
