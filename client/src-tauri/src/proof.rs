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
    offline::{self, Offline},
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
    /// Put files of a folder into the offline store and let the page play them from the file
    /// service.
    #[serde(default)]
    play: Option<Play>,
}

#[derive(Debug, Clone, Deserialize)]
struct Play {
    folder: PathBuf,
    /// A name for each audio file and its name in the folder.
    audio: BTreeMap<String, String>,
    cover: String,
    /// The configured server, whose `/health` and a WebSocket the page asks for, if it
    /// answers.
    #[serde(default)]
    server: Option<String>,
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

/// The loaded page of the app, not the empty one before it.
const LOADED: &str = "document.readyState === 'complete' && location.protocol !== 'about:'";

/// The value of a script in the page, asked for until it is `done`.
async fn wait_for(app: &AppHandle, script: &str, done: fn(&Value) -> bool) -> Option<Value> {
    let found: Arc<Mutex<Option<Value>>> = Arc::default();
    for _ in 0..LOOKS {
        if let Some(window) = app.get_webview_window(crate::MAIN_WINDOW) {
            let answer = found.clone();
            // Ignored: the next look asks again.
            let _ = window.eval_with_callback(script, move |value| {
                if let Ok(value) = serde_json::from_str::<Value>(&value) {
                    if done(&value) {
                        *answer.lock().unwrap_or_else(PoisonError::into_inner) = Some(value);
                    }
                }
            });
        }
        tokio::time::sleep(LOOK).await;
        let value = found.lock().unwrap_or_else(PoisonError::into_inner).take();
        if value.is_some() {
            return value;
        }
    }
    None
}

/// The page plays from the file service: the files are put where the store keeps them and the
/// address comes from the function the command uses, with its care for a proxy.
async fn play(app: &AppHandle, instructions: &Instructions, play: &Play) {
    let failed = |what: &str| report(app, instructions, json!({"event": "play", "failed": what}));
    let Some(server) = app.state::<Arc<AppState>>().config.server() else {
        return failed("no server is configured");
    };
    let store = app.state::<Offline>().store(&server.url);
    let mut names = play.audio.values().chain([&play.cover]);
    let copied = store.create().is_ok()
        && names
            .all(|name| std::fs::copy(play.folder.join(name), store.folder().join(name)).is_ok());
    if !copied {
        return failed("the files cannot be put into the store");
    }
    if wait_for(app, LOADED, |value| *value == true)
        .await
        .is_none()
    {
        return failed("the page did not load");
    }
    let Some(window) = app.get_webview_window(crate::MAIN_WINDOW) else {
        return failed("there is no window");
    };
    // The web engine has spoken to the server before it may get other settings.
    if let Some(server) = &play.server {
        let before = format!(
            "fetch({}).catch(() => {{}})",
            json!(format!("{server}/before"))
        );
        if window.eval(before).is_err() {
            return failed("the page takes no script");
        }
        tokio::time::sleep(Duration::from_secs(2)).await;
    }
    let base = match offline::address(app).await {
        Ok(base) => base,
        Err(failure) => return failed(failure.code),
    };
    let url = |name: &String| format!("{base}{name}");
    let files = json!({
        "audio": play.audio.iter().map(|(name, file)| (name, url(file))).collect::<BTreeMap<_, _>>(),
        "cover": url(&play.cover),
        "server": play.server,
    });
    // At once: the files are asked for right after the address is handed out.
    let start = format!(
        "window.__proof = {{}}; {PLAY}\n proofPlay({files})\
         .then((result) => {{ window.__proof = result; }}, \
         (error) => {{ window.__proof = {{ done: true, failed: String(error) }}; }});"
    );
    if window.eval(start).is_err() {
        return failed("the page takes no script");
    }
    let done = |value: &Value| value["done"] == true;
    match wait_for(app, "window.__proof || {}", done).await {
        Some(mut result) => {
            result["event"] = "play".into();
            report(app, instructions, result);
        }
        None => failed("the page did not finish"),
    }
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
