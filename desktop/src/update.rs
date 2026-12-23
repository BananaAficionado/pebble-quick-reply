//! Replacing the app with a newer version. The server looks for one and says when, and this does it.
//! Only a download signed by the project is installed.

use crate::{changed, launch, prefs, save_pref, shell};
use serde_json::{json, Value};
use std::sync::atomic::Ordering;
use std::time::Duration;
use tauri::utils::config::BundleType;
use tauri::utils::platform::bundle_type;
use tauri::{AppHandle, Manager};
use tauri_plugin_notification::NotificationExt;
use tauri_plugin_updater::{Update, UpdaterExt};

/// How this copy was installed, or nothing if it can't be replaced from inside.
pub fn kind() -> &'static str {
    let here = std::env::current_exe().map(|p| p.to_string_lossy().into_owned()).unwrap_or_default();
    match bundle_type() {
        // Still in the disk image, or somewhere macOS only lends out until the app is moved.
        Some(BundleType::App) if here.starts_with("/Volumes/") || here.contains("/AppTranslocation/") => "",
        Some(BundleType::App) => "app",
        Some(BundleType::Nsis) => "nsis",
        Some(BundleType::AppImage) if std::env::var_os("APPIMAGE").is_some() => "appimage",
        Some(BundleType::Deb) => "deb",
        Some(BundleType::Rpm) => "rpm",
        _ => "",
    }
}

/// Something the server says about updates.
pub fn said(app: &AppHandle, what: &Value) {
    match what["update"].as_str() {
        Some("found") => {
            let version = what["version"].as_str().unwrap_or("").to_string();
            let inner = app.clone();
            let text = format!("Update to {version}…");
            let _ = app.run_on_main_thread(move || {
                if let Some(item) = shell(&inner).updates.lock().unwrap().as_ref() {
                    let _ = item.set_text(text);
                }
            });
            let _ = app.notification().builder().title(format!("Quick Reply {version} is out")).body("Install it from Settings in Quick Reply.").show();
        }
        Some("install") => {
            let auto = what["auto"].as_bool().unwrap_or(false);
            let busy = app.get_webview_window("main").map(|w| w.is_focused().unwrap_or(false)).unwrap_or(false);
            if auto && busy {
                tell(app, json!({"later": true}));
            } else {
                install(app, auto);
            }
        }
        _ => {}
    }
}

fn tell(app: &AppHandle, what: Value) {
    let app = app.clone();
    std::thread::spawn(move || {
        // It may only just be starting again.
        for _ in 0..60 {
            if shell(&app).server.running() {
                let _ = shell(&app).server.ask("update_ended", what);
                return;
            }
            std::thread::sleep(Duration::from_millis(500));
        }
    });
}

async fn fetch(app: &AppHandle) -> tauri_plugin_updater::Result<Option<(Update, Vec<u8>)>> {
    let inner = app.clone();
    let updater = app.updater_builder().timeout(Duration::from_secs(30)).on_before_exit(move || shell(&inner).server.stop()).build()?;
    let Some(update) = updater.check().await? else { return Ok(None) };
    let bytes = update.download(|_, _| {}, || {}).await?;
    Ok(Some((update, bytes)))
}

fn install(app: &AppHandle, auto: bool) {
    if shell(app).updating.swap(true, Ordering::SeqCst) {
        return;
    }
    let app = app.clone();
    std::thread::spawn(move || {
        let failed = |problem: String| {
            shell(&app).updating.store(false, Ordering::SeqCst);
            tell(&app, json!({"problem": problem}));
        };
        let (update, bytes) = match tauri::async_runtime::block_on(fetch(&app)) {
            Ok(Some(found)) => found,
            Ok(None) => return failed("There was nothing newer to download".into()),
            Err(e) => return failed(format!("Couldn't download the update: {e}")),
        };
        save_pref(&app, "after_update", json!(if auto { "hide" } else { "show" }));
        // Its files are about to be replaced, which Windows doesn't allow while it runs.
        shell(&app).server.stop();
        let inner = app.clone();
        let _ = app.run_on_main_thread(move || changed(&inner));
        match update.install(bytes) {
            Ok(()) => app.request_restart(), // On Windows the installer has already taken over.
            Err(e) => {
                save_pref(&app, "after_update", Value::Null);
                shell(&app).updating.store(false, Ordering::SeqCst);
                launch(&app);
                tell(&app, json!({"problem": format!("Couldn't install the update: {e}")}));
            }
        }
    });
}

/// Whether to keep to the icon, if this start follows an update.
pub fn after(app: &AppHandle) -> Option<bool> {
    let hide = prefs(app)["after_update"].as_str().map(|w| w == "hide")?;
    save_pref(app, "after_update", Value::Null);
    Some(hide)
}
