//! The desktop app: a thin shell around the web client (ADR 0025).

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod config;

use tauri::{AppHandle, Manager};

/// The address of the server the app is connected to, if one is stored.
#[tauri::command]
fn server_get(app: AppHandle) -> Option<String> {
    let path = match app.path().app_config_dir() {
        Ok(folder) => folder.join("server.json"),
        Err(error) => {
            eprintln!("no configuration folder: {error}");
            return None;
        }
    };
    let server = config::read_server(&path);
    eprintln!(
        "server_get: {} from {}",
        server.as_deref().unwrap_or("no server"),
        path.display()
    );
    server
}

fn main() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![server_get])
        .run(tauri::generate_context!())
        .expect("failed to run the app");
}
