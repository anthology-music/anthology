//! Offline content in the native part (change offline-sync, design.md, decisions 5 to 7). The
//! web client gets no permission to reach the disk: it names keys, the native part owns the files.
//!
//! Each server has a folder of its own in the app's local data folder. The file service serves
//! the folder of the configured server and ends when that changes.

pub mod file_service;
#[cfg(target_os = "linux")]
pub mod proxy;
pub mod store;

use std::{
    collections::HashMap,
    path::PathBuf,
    sync::{Arc, Mutex as SyncMutex, MutexGuard, PoisonError},
};

use tauri::{AppHandle, Manager};
use tokio::{
    sync::{Mutex, RwLock},
    task::AbortHandle,
};

use crate::{
    commands::AppState,
    failure::Failure,
    net::{Net, Route},
};

use self::{
    file_service::FileService,
    store::{Space, Store},
};

/// The downloads that run, by the name of their file.
#[derive(Default)]
struct Downloads {
    running: SyncMutex<HashMap<String, AbortHandle>>,
    /// Every download holds it for reading until its file is closed.
    open: Arc<RwLock<()>>,
}

impl Downloads {
    fn running(&self) -> MutexGuard<'_, HashMap<String, AbortHandle>> {
        self.running.lock().unwrap_or_else(PoisonError::into_inner)
    }

    fn cancel(&self, name: &str) {
        if let Some(download) = self.running().get(name) {
            download.abort();
        }
    }

    /// Returns when no download has a file open any more.
    async fn cancel_all(&self) {
        for download in self.running().values() {
            download.abort();
        }
        drop(self.open.write().await);
    }
}

pub struct Offline {
    /// Holds the folders of the servers.
    root: PathBuf,
    /// The folder that is served and its service. Held while the server changes.
    service: Mutex<Option<(PathBuf, FileService)>>,
    downloads: Downloads,
    space: Space,
    #[cfg(target_os = "linux")]
    engine: Mutex<proxy::Engine>,
}

impl Offline {
    /// Also deletes what an earlier change of the server has left.
    pub fn new(root: PathBuf, server: Option<&str>) -> Self {
        // Without a configured server nothing is deleted: an unreadable `server.json` must not
        // cost the offline content.
        if let Some(server) = server {
            let (root, server) = (root.clone(), server.to_owned());
            std::thread::spawn(move || store::clear_others(&root, &server));
        }
        Self {
            root,
            service: Mutex::default(),
            downloads: Downloads::default(),
            space: Space::default(),
            #[cfg(target_os = "linux")]
            engine: Mutex::default(),
        }
    }

    pub fn store(&self, server: &str) -> Store {
        Store::new(self.root.join(store::folder_name(server)))
    }

    /// Fetch a file of the configured server into its folder.
    pub async fn download(
        &self,
        app: &AppHandle,
        name: String,
        path: &str,
        progress: impl FnMut(u64, u64) + Send + 'static,
    ) -> Result<(), Failure> {
        #[cfg(target_os = "linux")]
        let route = proxy::route(&configured(app)?).await;
        #[cfg(not(target_os = "linux"))]
        let route = Route::Default;
        self.fetch(|| configured(app), route, name, path, progress)
            .await
    }

    /// `server` is asked while a change of the server is held off, so that the download goes
    /// into the folder of the server it comes from, or does not start.
    async fn fetch(
        &self,
        server: impl FnOnce() -> Result<String, Failure>,
        route: Route,
        name: String,
        path: &str,
        progress: impl FnMut(u64, u64) + Send + 'static,
    ) -> Result<(), Failure> {
        let task = {
            // A change of the server waits, or this download sees the new one.
            let _service = self.service.lock().await;
            let server = server()?;
            let url = crate::download::resolve(&server, path).ok_or(Failure::REFUSED_PATH)?;
            let client = client(route)?;
            let store = self.store(&server);
            let space = self.space.clone();
            let open = self.downloads.open.clone().read_owned().await;
            let mut running = self.downloads.running();
            if running.get(&name).is_some_and(|task| !task.is_finished()) {
                return Err(Failure::BUSY);
            }
            let file = name.clone();
            let task = tokio::spawn(async move {
                let _open = open;
                store.download(&client, url, &file, &space, progress).await
            });
            running.insert(name, task.abort_handle());
            task
        };
        task.await.unwrap_or(Err(Failure::CANCELLED))
    }

    pub fn cancel(&self, name: &str) {
        self.downloads.cancel(name);
    }

    /// The names of the files that are being downloaded.
    pub fn downloading(&self) -> Vec<String> {
        let mut running = self.downloads.running();
        running.retain(|_, task| !task.is_finished());
        running.keys().cloned().collect()
    }

    /// Delete everything of the configured server, lists and outboxes included.
    pub async fn clear(&self, app: &AppHandle) -> Result<(), Failure> {
        let _service = self.service.lock().await;
        let server = configured(app)?;
        self.downloads.cancel_all().await;
        store::clear(self.store(&server).folder());
        Ok(())
    }

    /// Before another server is stored by `store_server`: ends the service, so that no address
    /// of the old server works any more, and deletes all offline content.
    pub async fn change_server(
        &self,
        store_server: impl FnOnce() -> Result<(), Failure>,
    ) -> Result<(), Failure> {
        let mut service = self.service.lock().await;
        self.downloads.cancel_all().await;
        *service = None;
        store::clear(&self.root);
        store_server()
    }
}

fn configured(app: &AppHandle) -> Result<String, Failure> {
    app.state::<Arc<AppState>>()
        .config
        .server()
        .map(|server| server.url)
        .ok_or(Failure::UNAVAILABLE)
}

/// A route that the client cannot take leaves it to its own.
fn client(route: Route) -> Result<reqwest::Client, Failure> {
    Net::default()
        .for_download_over(route)
        .or_else(|_| Net::default().for_download())
        .map_err(|_| Failure::CONNECTION_LOST)
}

/// The one way the address of the file service is handed out: every file name of the folder is
/// appended to it. Starts the service on first need. Asked again before each use: on Linux a
/// proxy may have been configured meanwhile.
pub async fn address(app: &AppHandle) -> Result<String, Failure> {
    let offline = app.state::<Offline>();
    let mut current = offline.service.lock().await;
    let server = configured(app)?;
    let store = offline.store(&server);
    let folder = store.folder();
    let service = match current.take() {
        Some((of, service)) if of == folder => service,
        _ => {
            store.create()?;
            FileService::start(folder.to_owned())
                .await
                .map_err(|_| Failure::UNAVAILABLE)?
        }
    };
    let (base, port) = (service.base(), service.address().port());
    *current = Some((folder.to_owned(), service));
    #[cfg(target_os = "linux")]
    {
        let mut engine = offline.engine.lock().await;
        engine.serves(port);
        engine.refresh(app, &server).await?;
    }
    #[cfg(not(target_os = "linux"))]
    let _ = port;
    Ok(base)
}

/// Before the interface asks whether the server can be reached: a computer that has left the
/// network of its proxy has to find it again.
pub async fn refresh(app: &AppHandle) -> Result<(), Failure> {
    #[cfg(target_os = "linux")]
    {
        let server = configured(app)?;
        let offline = app.state::<Offline>();
        let mut engine = offline.engine.lock().await;
        engine.refresh(app, &server).await?;
    }
    #[cfg(not(target_os = "linux"))]
    let _ = app;
    Ok(())
}

/// Before the page asks a server that `check_server` found: while the web engine has settings of
/// its own, they are those of one server.
pub async fn found(app: &AppHandle, server: &str) {
    #[cfg(target_os = "linux")]
    {
        let offline = app.state::<Offline>();
        let mut engine = offline.engine.lock().await;
        if engine.overrides() && engine.refresh(app, server).await.is_err() {
            eprintln!("the web engine keeps its proxy settings");
        }
    }
    #[cfg(not(target_os = "linux"))]
    let _ = (app, server);
}

#[cfg(test)]
mod tests;
