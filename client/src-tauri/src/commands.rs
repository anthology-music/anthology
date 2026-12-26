//! The commands of the interface: a thin layer over the other modules. A new one is also named
//! in `build.rs` and `capabilities/`.

use std::{
    path::PathBuf,
    sync::{Arc, Mutex, PoisonError},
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
    link::{self, ConnectLink},
    net::Net,
    offline::{
        self,
        store::{Files, List, Space, Store},
        Offline,
    },
    server_check::{self, Checked, Outcome},
    tray::{Entries, Labels},
    update::{self, Blocked, Fetched},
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
pub async fn check_server(app: AppHandle, address: String) -> Checked {
    let checked = server_check::check(&address, APP_ORIGIN, &Net::default()).await;
    if let (Outcome::Ok, Some(url)) = (checked.outcome, &checked.url) {
        offline::found(&app, url).await;
    }
    checked
}

#[tauri::command]
pub fn server_get(state: Shared<'_>) -> Option<Server> {
    state.config.server()
}

#[tauri::command]
pub async fn server_set(
    state: Shared<'_>,
    offline: State<'_, Offline>,
    server: Option<Server>,
) -> Result<(), Failure> {
    // Only an origin may name the entry of the sign-in and take downloads.
    let is_origin = |server: &Server| {
        address::candidates(&server.url)
            .is_some_and(|urls| urls.len() == 1 && address::origin(&urls[0]) == server.url)
    };
    if !server.as_ref().is_none_or(is_origin) {
        return Err(Failure::WRITE_FAILED);
    }
    let before = state.config.server().map(|server| server.url);
    if before.is_none() || before.as_deref() == server.as_ref().map(|server| server.url.as_str()) {
        return state.config.set_server(server.as_ref());
    }
    // The offline content of the previous server goes before the new one is stored.
    offline
        .change_server(|| state.config.set_server(server.as_ref()))
        .await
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

/// The link that was received, once; `None` if there is none.
#[tauri::command]
pub fn link_take(pending: State<'_, link::Pending>) -> Option<ConnectLink> {
    pending.take()
}

/// The update that was downloaded and waits to be installed.
#[derive(Default)]
pub struct PendingUpdate(Mutex<Option<Arc<Fetched>>>);

impl PendingUpdate {
    fn set(&self, fetched: Option<Arc<Fetched>>) {
        *self.0.lock().unwrap_or_else(PoisonError::into_inner) = fetched;
    }

    fn get(&self) -> Option<Arc<Fetched>> {
        self.0
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .clone()
    }
}

#[derive(Serialize)]
pub struct UpdateState {
    /// The ID of the package that replaces this app.
    package: Option<&'static str>,
    blocked: Option<Blocked>,
}

#[derive(Serialize)]
pub struct Downloaded {
    version: String,
}

#[derive(Clone, Serialize)]
struct UpdateProgress {
    received: u64,
    total: Option<u64>,
}

/// Why the app cannot replace itself, if it cannot.
fn blocked(app: &AppHandle, server: &str) -> Option<Blocked> {
    let program = std::env::current_exe().unwrap_or_default();
    let home = app.path().home_dir().ok();
    update::blocked(update::PACKAGE, server, &program, home.as_deref())
}

#[tauri::command]
pub fn update_state(app: AppHandle, state: Shared<'_>) -> Result<UpdateState, Failure> {
    let server = state.config.server().ok_or(Failure::UNAVAILABLE)?;
    Ok(UpdateState {
        package: update::PACKAGE,
        blocked: blocked(&app, &server.url),
    })
}

/// Ask the server of the app for a newer version and download it; `None` if there is none.
/// The interface passes a fresh access token; the address is the stored one.
pub async fn download_update(
    app: &AppHandle,
    token: Option<&str>,
) -> Result<Option<String>, Failure> {
    let state = app.state::<Arc<AppState>>();
    let server = state.config.server().ok_or(Failure::UNAVAILABLE)?.url;
    let package = update::PACKAGE
        .filter(|_| blocked(app, &server).is_none())
        .ok_or(Failure::NOT_INSTALLABLE)?;
    app.state::<PendingUpdate>().set(None);
    let mut reported: Option<Instant> = None;
    let fetched = update::fetch(app, &server, package, token, |received, total| {
        let due = reported.is_none_or(|at| at.elapsed() >= PROGRESS_EVERY);
        if due || total == Some(received) {
            reported = Some(Instant::now());
            // The download goes on if nobody listens.
            let _ = app.emit("update-progress", UpdateProgress { received, total });
        }
    })
    .await?;
    let fetched = fetched.map(Arc::new);
    let version = fetched.as_ref().map(|fetched| fetched.version().to_owned());
    app.state::<PendingUpdate>().set(fetched);
    Ok(version)
}

/// Install what `download_update` fetched and start the new version.
pub async fn install_update(app: &AppHandle) -> Result<(), Failure> {
    let fetched = app
        .state::<PendingUpdate>()
        .get()
        .ok_or(Failure::UPDATE_FAILED)?;
    let state = app.state::<Arc<AppState>>().inner().clone();
    // Without the note a link could be read a second time, which does no harm.
    let _ = state.config.set_updating(cfg!(windows));
    let installed = blocking(move || fetched.install()).await?;
    if let Err(failure) = installed {
        let _ = state.config.set_updating(false);
        return Err(failure);
    }
    // Windows has ended the app by now and its installer starts it again.
    app.request_restart();
    Ok(())
}

#[tauri::command]
pub async fn update_download(app: AppHandle, token: String) -> Result<Option<Downloaded>, Failure> {
    let version = download_update(&app, Some(&token)).await?;
    Ok(version.map(|version| Downloaded { version }))
}

/// The interface calls this after its way out: playback stopped, position and token stored.
#[tauri::command]
pub async fn update_install(app: AppHandle) -> Result<(), Failure> {
    install_update(&app).await
}

// --- offline content (change offline-sync, design.md, decisions 6 and 7) --------------------------

#[derive(Clone, Serialize)]
struct OfflineProgress<'a> {
    name: &'a str,
    received: u64,
    total: u64,
}

/// The store of the configured server.
fn offline_store(state: &Shared<'_>, offline: &State<'_, Offline>) -> Result<Store, Failure> {
    let server = state.config.server().ok_or(Failure::UNAVAILABLE)?;
    Ok(offline.store(&server.url))
}

/// The address of the file service; a file name is appended to it. Asked before each track.
#[tauri::command]
pub async fn offline_address(app: AppHandle) -> Result<String, Failure> {
    offline::address(&app).await
}

/// Asked before the interface probes whether the server can be reached.
#[tauri::command]
pub async fn offline_refresh(app: AppHandle) -> Result<(), Failure> {
    offline::refresh(&app).await
}

#[tauri::command]
pub async fn offline_list(
    state: Shared<'_>,
    offline: State<'_, Offline>,
) -> Result<Files, Failure> {
    let store = offline_store(&state, &offline)?;
    blocking(move || store.files()).await?
}

/// `name` is a file key or an image ID, `path` its address below `/api/v1/` at the server.
#[tauri::command]
pub async fn offline_download(
    app: AppHandle,
    offline: State<'_, Offline>,
    name: String,
    path: String,
) -> Result<(), Failure> {
    let events = app.clone();
    let file = name.clone();
    let mut reported: Option<Instant> = None;
    offline
        .download(&app, name, &path, move |received, total| {
            let due = reported.is_none_or(|at| at.elapsed() >= PROGRESS_EVERY);
            if due || total == received {
                reported = Some(Instant::now());
                let progress = OfflineProgress {
                    name: &file,
                    received,
                    total,
                };
                // The download goes on if nobody listens.
                let _ = events.emit("offline-progress", progress);
            }
        })
        .await
}

#[tauri::command]
pub fn offline_cancel(offline: State<'_, Offline>, name: String) {
    offline.cancel(&name);
}

/// Delete what no account's list names, except `playing` and what is being downloaded.
#[tauri::command]
pub async fn offline_remove(
    state: Shared<'_>,
    offline: State<'_, Offline>,
    mut playing: Vec<String>,
) -> Result<(), Failure> {
    let store = offline_store(&state, &offline)?;
    playing.extend(offline.downloading());
    blocking(move || store.remove_unused(&playing)).await?
}

/// Bytes a download may still take.
#[tauri::command]
pub async fn offline_free_space(app: AppHandle) -> Result<u64, Failure> {
    let folder = app
        .path()
        .app_local_data_dir()
        .map_err(|_| Failure::UNAVAILABLE)?;
    blocking(move || {
        let space = Space::default();
        std::fs::create_dir_all(&folder)
            .and_then(|()| (space.free)(&folder))
            .map(|free| free.saturating_sub(space.minimum))
            .map_err(|_| Failure::UNAVAILABLE)
    })
    .await?
}

#[tauri::command]
pub async fn offline_clear(app: AppHandle, offline: State<'_, Offline>) -> Result<(), Failure> {
    offline.clear(&app).await
}

#[tauri::command]
pub async fn offline_account_list_get(
    state: Shared<'_>,
    offline: State<'_, Offline>,
    account: String,
) -> Result<Option<List>, Failure> {
    let store = offline_store(&state, &offline)?;
    blocking(move || store.list_of(&account)).await?
}

#[tauri::command]
pub async fn offline_account_list_set(
    state: Shared<'_>,
    offline: State<'_, Offline>,
    account: String,
    list: List,
) -> Result<(), Failure> {
    let store = offline_store(&state, &offline)?;
    blocking(move || store.set_list(&account, &list)).await?
}

#[tauri::command]
pub async fn offline_other_lists_remove(
    state: Shared<'_>,
    offline: State<'_, Offline>,
    account: String,
) -> Result<(), Failure> {
    let store = offline_store(&state, &offline)?;
    blocking(move || store.remove_other_lists(&account)).await?
}

#[tauri::command]
pub async fn offline_outbox_get(
    state: Shared<'_>,
    offline: State<'_, Offline>,
    account: String,
) -> Result<Option<serde_json::Value>, Failure> {
    let store = offline_store(&state, &offline)?;
    blocking(move || store.outbox_of(&account)).await?
}

#[tauri::command]
pub async fn offline_outbox_set(
    state: Shared<'_>,
    offline: State<'_, Offline>,
    account: String,
    outbox: Option<serde_json::Value>,
) -> Result<(), Failure> {
    let store = offline_store(&state, &offline)?;
    blocking(move || store.set_outbox(&account, outbox.as_ref())).await?
}
