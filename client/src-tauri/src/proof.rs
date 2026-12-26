//! The app acting without a person, for the proof of updates, links and the file service
//! (tools/desktop-check/proof.py). Built only with the Cargo feature `proof`, never for a
//! release. It does what `proof.json` in the configuration folder says and appends what
//! happened, one JSON object per line, to the file named there.

use std::{
    collections::BTreeMap,
    fs::OpenOptions,
    io::Write,
    path::PathBuf,
    sync::{Arc, Mutex, PoisonError},
    time::Duration,
};

use serde::Deserialize;
use serde_json::{json, Value};
use tauri::{AppHandle, Manager, Runtime};

use crate::{
    commands::{self, AppState},
    config::{ConfigFile, Server},
    link::ConnectLink,
    offline::file_service::FileService,
};

/// The entry of the test value in the credential store. It is not the server's, so the
/// interface, which knows nothing of this, cannot touch it.
const ENTRY: &str = "https://proof.anthology.invalid";
/// What the page does with the files of the file service.
const PLAY: &str = include_str!("proof/play.js");
/// How long the page may take for it, in steps of `LOOK`.
const LOOKS: u32 = 600;
const LOOK: Duration = Duration::from_millis(500);

#[derive(Debug, Clone, Deserialize)]
struct Instructions {
    report: PathBuf,
    /// A test value to keep in the credential store.
    #[serde(default)]
    store: Option<String>,
    /// Update from the configured server.
    #[serde(default)]
    update: bool,
    /// Serve files of a folder through the file service and let the page play them.
    #[serde(default)]
    play: Option<Play>,
}

#[derive(Debug, Clone, Deserialize)]
struct Play {
    folder: PathBuf,
    /// A name for each audio file and its name in the folder.
    audio: BTreeMap<String, String>,
    cover: String,
    /// An address that only a proxy can receive.
    #[serde(default)]
    canary: Option<String>,
}

fn folder<R: Runtime>(app: &AppHandle<R>) -> Option<PathBuf> {
    app.path().app_config_dir().ok()
}

fn instructions<R: Runtime>(app: &AppHandle<R>) -> Option<Instructions> {
    let text = std::fs::read(folder(app)?.join("proof.json")).ok()?;
    serde_json::from_slice(&text).ok()
}

fn report<R: Runtime>(app: &AppHandle<R>, instructions: &Instructions, mut line: Value) {
    line["version"] = app.package_info().version.to_string().into();
    line["process"] = std::process::id().into();
    let written = OpenOptions::new()
        .create(true)
        .append(true)
        .open(&instructions.report)
        .and_then(|mut file| file.write_all(format!("{line}\n").as_bytes()));
    if written.is_err() {
        eprintln!("the proof cannot write its report");
    }
}

pub fn link<R: Runtime>(app: &AppHandle<R>, link: &ConnectLink) {
    if let Some(instructions) = instructions(app) {
        report(
            app,
            &instructions,
            json!({"event": "link", "server": link.server, "code": link.code}),
        );
    }
}

pub fn start(app: &AppHandle) {
    let Some(instructions) = instructions(app) else {
        return;
    };
    report(app, &instructions, json!({"event": "start"}));
    let app = app.clone();
    tauri::async_runtime::spawn(async move { act(app, instructions).await });
}

/// The page plays from the file service: the same code, started the same way, as the app's.
/// The service keeps running, so the process has to be ended from outside.
async fn play(app: &AppHandle, instructions: &Instructions, play: &Play) {
    let failed = |what: &str| report(app, instructions, json!({"event": "play", "failed": what}));
    let Ok(service) = FileService::start(play.folder.clone()).await else {
        return failed("the file service does not start");
    };
    let base = service.base();
    let url = |name: &String| format!("{base}{name}");
    let files = json!({
        "audio": play.audio.iter().map(|(name, file)| (name, url(file))).collect::<BTreeMap<_, _>>(),
        "cover": url(&play.cover),
        "canary": play.canary,
    });
    // Only the loaded page of the app, and only once.
    let start = format!(
        "if (!window.__proof && document.readyState === 'complete' && \
         location.protocol !== 'about:') {{ window.__proof = {{}}; {PLAY}\n proofPlay({files})\
         .then((result) => {{ window.__proof = result; }}, \
         (error) => {{ window.__proof = {{ done: true, failed: String(error) }}; }}); }}"
    );
    let found: Arc<Mutex<Option<Value>>> = Arc::default();
    for _ in 0..LOOKS {
        tokio::time::sleep(LOOK).await;
        let Some(window) = app.get_webview_window(crate::MAIN_WINDOW) else {
            continue;
        };
        if window.eval(start.as_str()).is_err() {
            continue;
        }
        let answer = found.clone();
        // Ignored: the next look asks again.
        let _ = window.eval_with_callback("window.__proof || {}", move |value| {
            if let Ok(value) = serde_json::from_str::<Value>(&value) {
                if value["done"] == true {
                    *answer.lock().unwrap_or_else(PoisonError::into_inner) = Some(value);
                }
            }
        });
        let result = found.lock().unwrap_or_else(PoisonError::into_inner).take();
        if let Some(mut result) = result {
            result["event"] = "play".into();
            report(app, instructions, result);
            // Dropping the service would stop it: it stays until the app is ended.
            std::future::pending::<()>().await;
        }
    }
    failed("the page did not finish");
}

async fn act(app: AppHandle, instructions: Instructions) {
    if let Some(files) = &instructions.play {
        return play(&app, &instructions, files).await;
    }
    // For the links alone the credential store stays untouched.
    if instructions.store.is_none() && !instructions.update {
        return;
    }
    let state = app.state::<Arc<AppState>>().inner().clone();
    let Some(entry) = folder(&app).map(|folder| ConfigFile::new(folder.join("proof-server.json")))
    else {
        return;
    };
    let server = Server {
        url: ENTRY.into(),
        device_id: None,
        insecure_confirmed: false,
    };
    if entry.set_server(Some(&server)).is_err() {
        return;
    }
    // The store may wait for a question of the system, which nobody answers: the report then
    // ends before "secret".
    let store = instructions.store.clone();
    let read = tauri::async_runtime::spawn_blocking(move || {
        let stored = store.map(|value| state.credentials.set(&entry, &value).is_ok());
        (stored, state.credentials.get(&entry))
    })
    .await;
    let Ok((stored, secret)) = read else {
        return;
    };
    if let Some(ok) = stored {
        report(&app, &instructions, json!({"event": "stored", "ok": ok}));
    }
    report(
        &app,
        &instructions,
        json!({"event": "secret", "value": secret.value, "available": secret.available}),
    );
    if !instructions.update {
        return;
    }
    let result = match commands::download_update(&app, None).await {
        Ok(Some(version)) => {
            report(
                &app,
                &instructions,
                json!({"event": "update", "result": "installing", "offered": version}),
            );
            match commands::install_update(&app).await {
                Ok(()) => return,
                Err(failure) => failure.code,
            }
        }
        Ok(None) => "none",
        Err(failure) => failure.code,
    };
    report(
        &app,
        &instructions,
        json!({"event": "update", "result": result}),
    );
}
