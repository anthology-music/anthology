//! The system ends the app: a signal, the end of the Windows session, or macOS terminating it
//! (logout, "Quit" in the Dock). Each takes the same way out as "Quit" (see `lifecycle`).

use tauri::AppHandle;

#[cfg(target_os = "macos")]
mod macos;
#[cfg(windows)]
mod windows;

/// Start to listen; call it once, after the main window exists.
pub fn watch(app: &AppHandle) {
    #[cfg(unix)]
    signals(app);
    #[cfg(target_os = "macos")]
    macos::watch(app);
    #[cfg(windows)]
    windows::watch(app);
}

/// The way out is done: end the app, or let macOS go on if it asked.
pub fn finish(app: &AppHandle) {
    #[cfg(target_os = "macos")]
    if macos::reply(app) {
        return;
    }
    app.exit(0);
}

/// The end of a Linux or macOS session, `kill`, and Ctrl+C.
#[cfg(unix)]
fn signals(app: &AppHandle) {
    use tokio::signal::unix::{signal, SignalKind};

    for kind in [
        SignalKind::terminate(),
        SignalKind::interrupt(),
        SignalKind::hangup(),
    ] {
        let app = app.clone();
        tauri::async_runtime::spawn(async move {
            let Ok(mut signals) = signal(kind) else {
                eprintln!("cannot watch a signal");
                return;
            };
            while signals.recv().await.is_some() {
                crate::lifecycle::quit_requested(&app);
            }
        });
    }
}
