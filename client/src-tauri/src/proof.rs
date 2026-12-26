//! The app acting without a person, for the proof of updates and links
//! (tools/desktop-check/proof.py). Built only with the Cargo feature `proof`, never for a
//! release. It does what `proof.json` in the configuration folder says and appends what
//! happened, one JSON object per line, to the file named there.

use std::{fs::OpenOptions, io::Write, path::PathBuf, sync::Arc};

use serde::Deserialize;
use serde_json::{json, Value};
use tauri::{AppHandle, Manager, Runtime};

use crate::{
    commands::{self, AppState},
    config::{ConfigFile, Server},
    link::ConnectLink,
};

/// The entry of the test value in the credential store. It is not the server's, so the
/// interface, which knows nothing of this, cannot touch it.
const ENTRY: &str = "https://proof.anthology.invalid";

#[derive(Debug, Clone, Deserialize)]
struct Instructions {
    report: PathBuf,
    /// A test value to keep in the credential store.
    #[serde(default)]
    store: Option<String>,
    /// Update from the configured server.
    #[serde(default)]
    update: bool,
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

async fn act(app: AppHandle, instructions: Instructions) {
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
