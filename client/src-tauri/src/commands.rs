//! The commands of the interface: a thin layer over the other modules. A new one is also named
//! in `build.rs` and `capabilities/`.

use std::{
    path::PathBuf,
    sync::Arc,
    time::{Duration, Instant},
};

use percent_encoding::percent_decode_str;
use serde::Serialize;
use tauri::{ipc::InvokeBody, AppHandle, Emitter, Manager, State};
use tauri_plugin_dialog::DialogExt;

use crate::{
    address,
    config::{ConfigFile, Server},
    credentials::{Credentials, Secret},
    device::{self, DeviceInfo},
    download,
    failure::Failure,
    lifecycle,
    net::Net,
    server_check::{self, Checked},
    tray::{Entries, Labels},
    web_data,
};

/// The app's origin, which the server check sends (server/anthology/api/cors.py).
const APP_ORIGIN: &str = if cfg!(windows) {
    "http://tauri.localhost"
} else {
    "tauri://localhost"
};
const PROGRESS_EVERY: Duration = Duration::from_millis(100);

pub struct AppState {
    pub config: ConfigFile,
    pub credentials: Credentials,
}

pub type Shared<'a> = State<'a, Arc<AppState>>;

#[derive(Serialize)]
pub struct Saved {
    saved: bool,
}

#[derive(Clone, Serialize)]
struct Progress<'a> {
    /// The caller's name for this download.
    id: &'a str,
    name: &'a str,
    received: u64,
    total: Option<u64>,
}

/// The credential store and the dialogs may wait for the user: never on the main thread.
async fn blocking<T: Send + 'static>(
    work: impl FnOnce() -> T + Send + 'static,
) -> Result<T, Failure> {
    tauri::async_runtime::spawn_blocking(work)
        .await
        .map_err(|_| Failure::UNAVAILABLE)
}

#[tauri::command]
pub async fn check_server(address: String) -> Checked {
    server_check::check(&address, APP_ORIGIN, &Net::default()).await
}

#[tauri::command]
pub fn server_get(state: Shared<'_>) -> Option<Server> {
    state.config.server()
}

#[tauri::command]
pub fn server_set(state: Shared<'_>, server: Option<Server>) -> Result<(), Failure> {
    // Only an origin may name the entry of the sign-in and take downloads.
    let is_origin = |server: &Server| {
        address::candidates(&server.url)
            .is_some_and(|urls| urls.len() == 1 && address::origin(&urls[0]) == server.url)
    };
    if !server.as_ref().is_none_or(is_origin) {
        return Err(Failure::WRITE_FAILED);
    }
    state.config.set_server(server.as_ref())
}

#[tauri::command]
pub fn device_info() -> DeviceInfo {
    device::info()
}

#[tauri::command]
pub async fn secret_get(state: Shared<'_>) -> Result<Secret, Failure> {
    let state = state.inner().clone();
    blocking(move || state.credentials.get(&state.config)).await
}

#[tauri::command]
pub async fn secret_set(state: Shared<'_>, value: String) -> Result<(), Failure> {
    let state = state.inner().clone();
    blocking(move || state.credentials.set(&state.config, &value)).await?
}

#[tauri::command]
pub async fn secret_delete(state: Shared<'_>) -> Result<(), Failure> {
    let state = state.inner().clone();
    blocking(move || state.credentials.delete(&state.config)).await?
}

#[tauri::command]
pub async fn web_data_clear(app: AppHandle) -> Result<(), Failure> {
    let window = app
        .get_webview_window(crate::MAIN_WINDOW)
        .ok_or(Failure::UNAVAILABLE)?;
    blocking(move || web_data::clear(&window)).await?
}

#[tauri::command]
pub fn tray_state(app: AppHandle, can_play: bool, playing: bool, labels: Labels) {
    // Without a tray icon there is nothing to update; a failed update keeps the old entry.
    if let Some(entries) = app.try_state::<Entries>() {
        if entries.set(can_play, playing, &labels).is_err() {
            eprintln!("cannot update the tray menu");
        }
    }
}

#[tauri::command]
pub fn window_hide(app: AppHandle) {
    lifecycle::kept_open(&app);
    if let Some(window) = app.get_webview_window(crate::MAIN_WINDOW) {
        // Best effort: a window manager may refuse.
        let _ = window.hide();
    }
}

#[tauri::command]
pub fn window_show(app: AppHandle) {
    crate::show_main_window(&app);
}

#[tauri::command]
pub fn app_quit(app: AppHandle) {
    lifecycle::end(&app);
}

/// Ask where to save; `None` if the user cancelled.
async fn choose(app: &AppHandle, name: String) -> Result<Option<PathBuf>, Failure> {
    let mut dialog = app.dialog().file().set_file_name(name);
    if let Some(window) = app.get_webview_window(crate::MAIN_WINDOW) {
        dialog = dialog.set_parent(&window);
    }
    match blocking(move || dialog.blocking_save_file()).await? {
        Some(path) => path
            .into_path()
            .map(Some)
            .map_err(|_| Failure::WRITE_FAILED),
        None => Ok(None),
    }
}

#[tauri::command]
pub async fn save_url(
    app: AppHandle,
    state: Shared<'_>,
    id: String,
    path: String,
    name: String,
) -> Result<Saved, Failure> {
    let url = state
        .config
        .server()
        .and_then(|server| download::resolve(&server.url, &path))
        .ok_or(Failure::REFUSED_PATH)?;
    let Some(target) = choose(&app, download::file_name(&name)).await? else {
        return Ok(Saved { saved: false });
    };
    let client = Net::default()
        .for_download()
        .map_err(|_| Failure::CONNECTION_LOST)?;
    let name = target
        .file_name()
        .map_or_else(String::new, |name| name.to_string_lossy().into_owned());
    let mut reported: Option<Instant> = None;
    download::fetch(&client, url, &target, |received, total| {
        let due = reported.is_none_or(|at| at.elapsed() >= PROGRESS_EVERY);
        if due || total == Some(received) {
            reported = Some(Instant::now());
            let progress = Progress {
                id: &id,
                name: &name,
                received,
                total,
            };
            // The download goes on if nobody listens.
            let _ = app.emit("download-progress", progress);
        }
    })
    .await?;
    Ok(Saved { saved: true })
}

/// The bytes are the body of the request; over the fallback without the custom protocol they
/// arrive as a list of numbers.
fn bytes(body: &InvokeBody) -> Option<Vec<u8>> {
    match body {
        InvokeBody::Raw(bytes) => Some(bytes.clone()),
        InvokeBody::Json(value) => serde_json::from_value(value.clone()).ok(),
    }
}

#[tauri::command]
pub async fn save_bytes(
    app: AppHandle,
    request: tauri::ipc::Request<'_>,
) -> Result<Saved, Failure> {
    let content = bytes(request.body()).ok_or(Failure::WRITE_FAILED)?;
    let name = request
        .headers()
        .get("x-file-name")
        .and_then(|value| value.to_str().ok())
        .map(|value| percent_decode_str(value).decode_utf8_lossy().into_owned())
        .unwrap_or_default();
    let Some(target) = choose(&app, download::file_name(&name)).await? else {
        return Ok(Saved { saved: false });
    };
    blocking(move || download::save_bytes(&target, &content)).await??;
    Ok(Saved { saved: true })
}
