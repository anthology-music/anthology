//! The desktop app: a thin shell around the web client (ADR 0025).

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod address;
mod commands;
mod config;
mod credentials;
mod device;
mod download;
mod failure;
mod navigation;
mod net;
mod server_check;
#[cfg(test)]
mod testing;
mod web_data;

use std::sync::Arc;

use tauri::{webview::NewWindowResponse, App, AppHandle, Manager, Url, WebviewWindowBuilder};

use crate::{
    commands::AppState, config::ConfigFile, credentials::Credentials, navigation::Navigation,
};

pub const MAIN_WINDOW: &str = "main";

fn show_main_window(app: &AppHandle) {
    if let Some(window) = app.get_webview_window(MAIN_WINDOW) {
        // Best effort: a window manager may refuse.
        let _ = window.unminimize();
        let _ = window.show();
        let _ = window.set_focus();
    }
}

fn open_in_browser(url: &Url) {
    // Neither the address nor the system's message is logged: addresses may be signed.
    if tauri_plugin_opener::open_url(url.as_str(), None::<&str>).is_err() {
        eprintln!("the browser cannot be opened");
    }
}

/// The window of the configuration, with the rule for what it may show.
fn create_main_window(app: &App) -> tauri::Result<()> {
    let config = app
        .config()
        .app
        .windows
        .iter()
        .find(|window| window.label == MAIN_WINDOW)
        .cloned()
        .expect("the configuration names the main window");
    let dev = app
        .config()
        .build
        .dev_url
        .clone()
        .filter(|_| tauri::is_dev());
    let new_dev = dev.clone();
    WebviewWindowBuilder::from_config(app, &config)?
        .on_navigation(move |url| {
            let decision = navigation::navigation(url, cfg!(windows), dev.as_ref());
            if decision == Navigation::Browser {
                open_in_browser(url);
            }
            decision == Navigation::Stay
        })
        .on_new_window(move |url, _features| {
            if navigation::navigation(&url, cfg!(windows), new_dev.as_ref()) == Navigation::Browser
            {
                open_in_browser(&url);
            }
            NewWindowResponse::Deny
        })
        .build()?;
    Ok(())
}

fn main() {
    tauri::Builder::default()
        // First, so that a second start ends before anything else happens: two instances
        // would exchange the same refresh token.
        .plugin(tauri_plugin_single_instance::init(
            |app, _arguments, _folder| show_main_window(app),
        ))
        .plugin(tauri_plugin_dialog::init())
        .setup(|app| {
            let folder = app.path().app_config_dir()?;
            app.manage(Arc::new(AppState {
                config: ConfigFile::new(folder.join("server.json")),
                credentials: Credentials::system(),
            }));
            create_main_window(app)?;
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            commands::check_server,
            commands::server_get,
            commands::server_set,
            commands::device_info,
            commands::secret_get,
            commands::secret_set,
            commands::secret_delete,
            commands::save_url,
            commands::save_bytes,
            commands::web_data_clear,
        ])
        .run(tauri::generate_context!())
        .expect("failed to run the app");
}
