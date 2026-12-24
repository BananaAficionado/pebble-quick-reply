//! Quick Reply for macOS, Windows and Linux: an icon in the menu bar or tray that runs the same server
//! as everywhere else, and shows its management page in a window.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod server;
mod update;

use serde_json::{json, Value};
use server::Server;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{channel, Sender};
use std::sync::Mutex;
use std::time::{Duration, Instant};
use tauri::ipc::{Invoke, InvokeBody, InvokeError};
use tauri::menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::webview::NewWindowResponse;
use tauri::{AppHandle, Manager, PhysicalPosition, RunEvent, Url, WebviewUrl, WebviewWindow, WebviewWindowBuilder, WindowEvent, Wry};
use tauri_plugin_autostart::ManagerExt;
use tauri_plugin_opener::OpenerExt;

const RELEASES: &str = "https://github.com/BananaAficionado/pebble-quick-reply/releases/latest";
/// The window's own page, for when the server isn't running.
const WAITING: &str = if cfg!(windows) { "http://tauri.localhost/waiting.html" } else { "tauri://localhost/waiting.html" };
const PANEL: (f64, f64) = (340.0, 492.0);

struct Shell {
    server: Server,
    panel_hidden: Mutex<Instant>,
    /// The part of the management page to show once there is one.
    wanted: Mutex<String>,
    awake: Sender<bool>,
    checks: Mutex<Vec<(&'static str, CheckMenuItem<Wry>)>>,
    power: Mutex<Option<MenuItem<Wry>>>,
    updates: Mutex<Option<MenuItem<Wry>>>,
    /// A new version is being put in place.
    updating: AtomicBool,
}

fn shell(app: &AppHandle) -> tauri::State<'_, Shell> {
    app.state::<Shell>()
}

// Choices about the app itself. Everything else is the server's.

fn prefs_file(app: &AppHandle) -> Option<std::path::PathBuf> {
    Some(app.path().app_data_dir().ok()?.join("app.json"))
}

fn prefs(app: &AppHandle) -> Value {
    let saved = prefs_file(app).and_then(|p| std::fs::read(p).ok()).and_then(|b| serde_json::from_slice(&b).ok());
    match saved {
        Some(Value::Object(o)) => Value::Object(o),
        _ => json!({}),
    }
}

fn pref(app: &AppHandle, name: &str) -> bool {
    if name == "login" {
        return app.autolaunch().is_enabled().unwrap_or(false);
    }
    prefs(app)[name].as_bool().unwrap_or(name == "dock")
}

fn save_pref(app: &AppHandle, name: &str, value: Value) {
    let mut all = prefs(app);
    all[name] = value;
    if let Some(path) = prefs_file(app) {
        let _ = std::fs::create_dir_all(path.parent().unwrap());
        let _ = std::fs::write(path, all.to_string());
    }
}

fn set_pref(app: &AppHandle, name: &str, on: bool) {
    match name {
        "login" => {
            let auto = app.autolaunch();
            let _ = if on { auto.enable() } else { auto.disable() };
        }
        "awake" | "dock" => save_pref(app, name, json!(on)),
        _ => return,
    }
    apply_prefs(app);
}

fn apply_prefs(app: &AppHandle) {
    let _ = shell(app).awake.send(pref(app, "awake"));
    #[cfg(target_os = "macos")]
    {
        use tauri::ActivationPolicy::{Accessory, Regular};
        let _ = app.set_activation_policy(if pref(app, "dock") { Regular } else { Accessory });
    }
    for (name, item) in shell(app).checks.lock().unwrap().iter() {
        let _ = item.set_checked(pref(app, name));
    }
}

/// Holds the computer awake from one thread, as Windows ties that to the thread that asked.
fn keeper() -> Sender<bool> {
    let (tell, told) = channel::<bool>();
    std::thread::spawn(move || {
        let mut held = None;
        while let Ok(on) = told.recv() {
            if on && held.is_none() {
                held = keepawake::Builder::default()
                    .idle(true)
                    .display(false)
                    .reason("So your watch can reach it")
                    .app_name("Quick Reply")
                    .app_reverse_domain("io.github.bananaaficionado.quickreply")
                    .create()
                    .ok();
            } else if !on {
                held = None;
            }
        }
    });
    tell
}

// Windows

fn elsewhere(app: &AppHandle, url: &Url) {
    if matches!(url.scheme(), "https" | "http") {
        let _ = app.opener().open_url(url.as_str(), None::<&str>);
    }
}

fn show_main(app: &AppHandle, view: &str) {
    *shell(app).wanted.lock().unwrap() = view.to_string();
    let window = match app.get_webview_window("main") {
        Some(w) => w,
        None => {
            let (inside, outside) = (app.clone(), app.clone());
            let made = WebviewWindowBuilder::new(app, "main", WebviewUrl::App("waiting.html".into()))
                .title("Quick Reply")
                .inner_size(1120.0, 780.0)
                .min_inner_size(420.0, 480.0)
                .on_navigation(move |url| {
                    let ours = url.scheme() == "tauri" || url.host_str() == Some("tauri.localhost");
                    if ours || shell(&inside).server.owns(url) {
                        return true;
                    }
                    elsewhere(&inside, url);
                    false
                })
                .on_new_window(move |url, _| {
                    elsewhere(&outside, &url);
                    NewWindowResponse::Deny
                })
                .build();
            let Ok(w) = made else { return };
            w
        }
    };
    let _ = window.show();
    let _ = window.unminimize();
    let _ = window.set_focus();
    if shell(app).server.running() {
        enter(app, &window);
    }
}

/// Goes to the management page, signed in.
fn enter(app: &AppHandle, window: &WebviewWindow) {
    let view = std::mem::take(&mut *shell(app).wanted.lock().unwrap());
    let Some(page) = shell(app).server.page(&view) else { return };
    let there = window.url().map(|u| shell(app).server.owns(&u)).unwrap_or(false);
    if there {
        // Already signed in: only turn to the right part, and leave anything half typed alone.
        if !view.is_empty() {
            let _ = window.eval(format!("location.hash = {}", json!(format!("#{view}"))));
        }
    } else {
        let _ = window.navigate(page);
    }
}

fn show_panel(app: &AppHandle, icon: Option<tauri::Rect>) {
    let Some(panel) = app.get_webview_window("panel") else { return };
    // Clicking the icon takes the focus from the panel, which hides it. That click means "close".
    if panel.is_visible().unwrap_or(false) || shell(app).panel_hidden.lock().unwrap().elapsed() < Duration::from_millis(250) {
        let _ = panel.hide();
        return;
    }
    if let Some(icon) = icon {
        let (at, size) = (icon.position.to_physical::<f64>(1.0), icon.size.to_physical::<f64>(1.0));
        let middle = (at.x + size.width / 2.0, at.y + size.height / 2.0);
        if let Ok(Some(screen)) = app.monitor_from_point(middle.0, middle.1) {
            let scale = screen.scale_factor();
            let (w, h, gap) = (PANEL.0 * scale, PANEL.1 * scale, 6.0 * scale);
            let (left, top) = (screen.position().x as f64, screen.position().y as f64);
            let (right, bottom) = (left + screen.size().width as f64, top + screen.size().height as f64);
            let x = (middle.0 - w / 2.0).clamp(left + gap, (right - w - gap).max(left + gap));
            let y = if middle.1 < (top + bottom) / 2.0 { at.y + size.height + gap } else { at.y - h - gap };
            let _ = panel.set_position(PhysicalPosition::new(x, y.clamp(top, (bottom - h).max(top))));
        }
    }
    let _ = panel.show();
    let _ = panel.set_focus();
}

fn build_panel(app: &AppHandle) -> tauri::Result<()> {
    let panel = WebviewWindowBuilder::new(app, "panel", WebviewUrl::App("index.html".into()))
        .title("Quick Reply")
        .inner_size(PANEL.0, PANEL.1)
        .resizable(false)
        .decorations(false)
        .transparent(true)
        .always_on_top(true)
        .skip_taskbar(true)
        .visible(false)
        .build()?;
    let (app, me) = (app.clone(), panel.clone());
    panel.on_window_event(move |event| {
        if let WindowEvent::Focused(false) = event {
            *shell(&app).panel_hidden.lock().unwrap() = Instant::now();
            let _ = me.hide();
        }
    });
    Ok(())
}

// What the panel and the waiting page can ask for.

/// Whether the server runs, and what the management page's own state says.
fn glance(app: &AppHandle) -> Value {
    let server = &shell(app).server;
    let mut out = json!({
        "running": server.running(), "starting": server.starting() || shell(app).updating.load(Ordering::SeqCst), "error": server.error(), "mac": cfg!(target_os = "macos"),
        "version": app.package_info().version.to_string(),
        "prefs": {"login": pref(app, "login"), "awake": pref(app, "awake"), "dock": pref(app, "dock")},
    });
    if server.running() {
        out["state"] = server.ask("state", json!({})).unwrap_or(Value::Null);
    }
    out
}

/// Answers those two pages. The work is done on its own thread, as the server can be slow, but the answer goes out
/// from the main one. A page that's replaced meanwhile is dropped there too, and answering a dropped page from
/// any other thread can end the app on a Mac: https://github.com/tauri-apps/wry/issues/1822
fn answer(invoke: Invoke<Wry>) -> bool {
    let (message, resolver) = (invoke.message, invoke.resolver);
    let app = message.webview_ref().app_handle().clone();
    let asked = message.command().to_string();
    if !matches!(asked.as_str(), "glance" | "send_test" | "choose" | "act") {
        return false;
    }
    let with = match message.payload() {
        InvokeBody::Json(v) => v.clone(),
        _ => Value::Null,
    };
    std::thread::spawn(move || {
        let what = with["what"].as_str().unwrap_or("").to_string();
        let done = match asked.as_str() {
            "glance" => Ok(glance(&app)),
            "send_test" => shell(&app).server.ask("send_test", json!({})),
            _ => Ok(Value::Null),
        };
        let inner = app.clone();
        let _ = app.run_on_main_thread(move || {
            match asked.as_str() {
                "choose" => set_pref(&inner, &what, with["on"] == true),
                "act" => run(&inner, &what),
                _ => {}
            }
            resolver.respond(done.map_err(InvokeError::from));
        });
    });
    true
}

/// Everything the menu and the panel's buttons do.
fn run(app: &AppHandle, what: &str) {
    if what != "power" {
        if let Some(panel) = app.get_webview_window("panel") {
            let _ = panel.hide();
        }
    }
    match what {
        "quit" => app.exit(0),
        "power" => {
            if shell(app).server.running() {
                shell(app).server.stop();
                changed(app);
            } else {
                launch(app);
            }
        }
        "test" => {
            let app = app.clone();
            std::thread::spawn(move || {
                let _ = shell(&app).server.ask("send_test", json!({}));
            });
        }
        "folder" => {
            if let Ok(folder) = app.path().app_data_dir() {
                let _ = app.opener().open_path(folder.to_string_lossy(), None::<&str>);
            }
        }
        "updates" if shell(app).server.running() => {
            show_main(app, "settings");
            let app = app.clone();
            std::thread::spawn(move || {
                let _ = shell(&app).server.ask("check_updates", json!({}));
            });
        }
        "updates" => {
            let _ = app.opener().open_url(RELEASES, None::<&str>);
        }
        "login" | "awake" | "dock" => set_pref(app, what, !pref(app, what)),
        "overview" | "phone" | "accounts" | "suggestions" | "usage" | "activity" | "settings" => show_main(app, what),
        "open" => show_main(app, ""),
        _ => {}
    }
}

/// The server started or stopped, so whatever shows that is out of date.
fn changed(app: &AppHandle) {
    let on = shell(app).server.running();
    if let Some(item) = shell(app).power.lock().unwrap().as_ref() {
        let _ = item.set_text(if on { "Pause Quick Reply" } else { "Start Quick Reply" });
    }
    if let Some(tray) = app.tray_by_id("tray") {
        let _ = tray.set_tooltip(Some(if on { "Quick Reply" } else { "Quick Reply is paused" }));
    }
    if let Some(panel) = app.get_webview_window("panel") {
        let _ = panel.eval("refresh()");
    }
    if let Some(window) = app.get_webview_window("main") {
        if on {
            enter(app, &window);
        } else {
            let _ = window.navigate(Url::parse(WAITING).unwrap());
        }
    }
}

fn launch(app: &AppHandle) {
    if shell(app).updating.load(Ordering::SeqCst) {
        return;
    }
    let app = app.clone();
    std::thread::spawn(move || {
        let folder = app.path().app_data_dir().map_err(|e| e.to_string());
        let program = app.path().resource_dir().map_err(|e| e.to_string());
        let app2 = app.clone();
        let tell = move || {
            let inner = app2.clone();
            let _ = app2.run_on_main_thread(move || changed(&inner));
        };
        if let (Ok(folder), Ok(program)) = (folder, program) {
            let about = [app.package_info().version.to_string(), update::kind().to_string()];
            let app2 = app.clone();
            shell(&app).server.start(&program.join("server"), &folder, &about, tell, move |what| update::said(&app2, &what));
        }
    });
}

fn build_tray(app: &AppHandle) -> tauri::Result<()> {
    let item = |id: &str, text: &str| MenuItem::with_id(app, id, text, true, None::<&str>);
    let check = |id: &str, text: &str| CheckMenuItem::with_id(app, id, text, true, pref(app, id), None::<&str>);
    let line = || PredefinedMenuItem::separator(app);
    let (login, awake, dock) = (
        check("login", if cfg!(target_os = "macos") { "Open at Login" } else { "Start when you sign in" })?,
        check("awake", "Keep This Computer Awake")?,
        check("dock", "Show in the Dock")?,
    );
    let power = item("power", "Start Quick Reply")?;
    let updates = item("updates", "Check for Updates…")?;
    let menu = Menu::with_items(
        app,
        &[
            &item("open", "Open Quick Reply")?,
            &item("phone", "Pair a Phone…")?,
            &item("usage", "AI Usage")?,
            &item("test", "Send a Test Message")?,
            &line()?,
            &login,
            &awake,
        ],
    )?;
    if cfg!(target_os = "macos") {
        menu.append(&dock)?;
    }
    menu.append_items(&[
        &line()?,
        &power,
        &item("folder", "Show the Data Folder")?,
        &updates,
        &line()?,
        &item("quit", "Quit Quick Reply")?,
    ])?;
    *shell(app).checks.lock().unwrap() = vec![("login", login), ("awake", awake), ("dock", dock)];
    *shell(app).power.lock().unwrap() = Some(power);
    *shell(app).updates.lock().unwrap() = Some(updates);

    let picture = if cfg!(target_os = "macos") {
        tauri::include_image!("icons/tray-mac.png")
    } else {
        tauri::include_image!("icons/tray.png")
    };
    TrayIconBuilder::with_id("tray")
        .icon(picture)
        .icon_as_template(true)
        .tooltip("Quick Reply")
        .menu(&menu)
        // Linux only has the menu.
        .show_menu_on_left_click(cfg!(target_os = "linux"))
        .on_menu_event(|app, event| run(app, event.id().as_ref()))
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click { button: MouseButton::Left, button_state: MouseButtonState::Up, rect, .. } = event {
                show_panel(tray.app_handle(), Some(rect));
            }
        })
        .build(app)?;
    Ok(())
}

fn main() {
    // Started with the computer, it keeps to its icon.
    let quiet = std::env::args().any(|a| a == "--hidden");
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| show_main(app, "")))
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_notification::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .plugin(tauri_plugin_autostart::init(tauri_plugin_autostart::MacosLauncher::LaunchAgent, Some(vec!["--hidden"])))
        .invoke_handler(answer)
        .manage(Shell {
            server: Server::default(),
            panel_hidden: Mutex::new(Instant::now() - Duration::from_secs(9)),
            wanted: Mutex::default(),
            awake: keeper(),
            checks: Mutex::default(),
            power: Mutex::default(),
            updates: Mutex::default(),
            updating: AtomicBool::new(false),
        })
        .setup(move |app| {
            let app = app.handle();
            build_tray(app)?;
            if !cfg!(target_os = "linux") {
                build_panel(app)?;
            }
            apply_prefs(app);
            let quiet = update::after(app).unwrap_or(quiet);
            launch(app);
            if !quiet {
                show_main(app, "");
            }
            Ok(())
        })
        .on_window_event(|window, event| {
            // Closing the window leaves it running. Quitting is in the menu.
            if let (WindowEvent::CloseRequested { api, .. }, "main") = (event, window.label()) {
                api.prevent_close();
                let _ = window.hide();
            }
        })
        .build(tauri::generate_context!())
        .expect("Quick Reply couldn't start");
    app.run(|app, event| match event {
        RunEvent::Exit => shell(app).server.stop(),
        #[cfg(target_os = "macos")]
        RunEvent::Reopen { .. } => show_main(app, ""),
        _ => {}
    });
}
