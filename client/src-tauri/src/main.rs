//! The desktop app: a thin shell around the web client (ADR 0025).

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod address;
mod commands;
mod config;
mod credentials;
mod device;
mod download;
mod failure;
mod lifecycle;
mod link;
mod navigation;
mod net;
mod offline;
#[cfg(feature = "proof")]
mod proof;
mod server_check;
mod session_end;
#[cfg(test)]
mod testing;
mod tray;
mod update;
mod web_data;

use std::sync::Arc;

use tauri::{
    webview::NewWindowResponse, App, AppHandle, Manager, RunEvent, Url, WebviewWindowBuilder,
    WindowEvent,
};

use crate::{
    commands::AppState, config::ConfigFile, credentials::Credentials, lifecycle::Lifecycle,
    navigation::Navigation,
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

/// A second start of the app: show the window, and take the link it was started with.
fn second_start(app: &AppHandle, arguments: Vec<String>) {
    show_main_window(app);
    // macOS delivers links as events, to the running app (`watch_links`).
    if let Some(link) = link::from_arguments(arguments.into_iter().map(Into::into)) {
        link::receive(app, link);
    }
}

/// The link the app was started with, and on macOS every later one.
fn watch_links(app: &App) {
    #[cfg(not(target_os = "macos"))]
    {
        // The installer of an update starts the app with the arguments it had: a link that
        // was already read must not come back.
        let after_update = app.state::<Arc<AppState>>().config.take_updating();
        if let Some(link) = link::from_arguments(std::env::args_os()) {
            if !after_update {
                link::receive(app.handle(), link);
            }
        }
    }
    #[cfg(target_os = "macos")]
    {
        use tauri_plugin_deep_link::DeepLinkExt;

        let take = |app: &AppHandle, urls: Vec<Url>| {
            for url in urls {
                if let Some(link) = link::parse(url.as_str()) {
                    show_main_window(app);
                    link::receive(app, link);
                }
            }
        };
        let handle = app.handle().clone();
        app.deep_link()
            .on_open_url(move |event| take(&handle, event.urls()));
        // One that arrived before anyone listened.
        if let Ok(Some(urls)) = app.deep_link().get_current() {
            take(app.handle(), urls);
        }
    }
}

fn main() {
    let builder = tauri::Builder::default()
        // First, so that a second start ends before anything else happens: two instances
        // would exchange the same refresh token.
        .plugin(tauri_plugin_single_instance::init(
            |app, arguments, _folder| second_start(app, arguments),
        ))
        // Its commands are in no capability: the interface has no access to the updater.
        .plugin(tauri_plugin_updater::Builder::new().build());
    // Only macOS needs it at run time; the other systems pass a link as an argument, and the
    // packages of all three register the scheme from the configuration.
    #[cfg(target_os = "macos")]
    let builder = builder.plugin(tauri_plugin_deep_link::init());
    builder
        .plugin(tauri_plugin_dialog::init())
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                if window.label() == MAIN_WINDOW {
                    api.prevent_close();
                    lifecycle::close_requested(window.app_handle());
                }
            }
        })
        // The entries of the tray and of the menu of the app (macOS).
        .on_menu_event(|app, event| tray::chosen(app, event.id().as_ref()))
        .setup(|app| {
            let folder = app.path().app_config_dir()?;
            app.manage(Arc::new(AppState {
                config: ConfigFile::new(folder.join("server.json")),
                credentials: Credentials::system(),
            }));
            let server = app.state::<Arc<AppState>>().config.server();
            app.manage(offline::Offline::new(
                app.path().app_local_data_dir()?.join("offline"),
                server.as_ref().map(|server| server.url.as_str()),
            ));
            app.manage(Lifecycle::default());
            app.manage(link::Pending::default());
            app.manage(commands::PendingUpdate::default());
            #[cfg(feature = "proof")]
            proof::start(app.handle());
            watch_links(app);
            create_main_window(app)?;
            // Without a tray icon the app still works; a second start shows the window.
            if let Err(error) = tray::create(app) {
                eprintln!("no tray icon: {error}");
            }
            session_end::watch(app.handle());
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
            commands::tray_state,
            commands::window_hide,
            commands::window_show,
            commands::app_quit,
            commands::link_take,
            commands::update_state,
            commands::update_download,
            commands::update_install,
            commands::offline_address,
            commands::offline_refresh,
            commands::offline_list,
            commands::offline_download,
            commands::offline_cancel,
            commands::offline_remove,
            commands::offline_free_space,
            commands::offline_clear,
            commands::offline_account_list_get,
            commands::offline_account_list_set,
            commands::offline_other_lists_remove,
            commands::offline_outbox_get,
            commands::offline_outbox_set,
        ])
        .build(tauri::generate_context!())
        .expect("failed to run the app")
        .run(|app, event| match event {
            // Every way the app ends by itself or through Tauri.
            RunEvent::Exit => download::PARTIALS.remove(),
            // A click on the icon in the Dock.
            #[cfg(target_os = "macos")]
            RunEvent::Reopen { .. } => show_main_window(app),
            _ => {
                let _ = app;
            }
        });
}
