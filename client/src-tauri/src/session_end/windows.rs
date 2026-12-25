//! Windows asks each window whether the session may end. The app answers "not yet", takes its
//! way out and ends, within the time Windows grants; the session then goes on ending.

use std::sync::OnceLock;

use tauri::{AppHandle, Manager};
use windows_sys::Win32::{
    Foundation::{HWND, LPARAM, LRESULT, WPARAM},
    UI::{
        Shell::{DefSubclassProc, SetWindowSubclass},
        WindowsAndMessaging::{WM_ENDSESSION, WM_QUERYENDSESSION},
    },
};

static APP: OnceLock<AppHandle> = OnceLock::new();

unsafe extern "system" fn procedure(
    window: HWND,
    message: u32,
    wparam: WPARAM,
    lparam: LPARAM,
    _id: usize,
    _data: usize,
) -> LRESULT {
    match (message, APP.get()) {
        (WM_QUERYENDSESSION, Some(app)) => {
            crate::lifecycle::quit_requested(app);
            return 0;
        }
        // Ends at once, without a way out: Tauri stops the process next.
        (WM_ENDSESSION, _) if wparam != 0 => crate::download::PARTIALS.remove(),
        _ => {}
    }
    // SAFETY: the next procedure of the same window, with what we got.
    unsafe { DefSubclassProc(window, message, wparam, lparam) }
}

/// Runs on the thread of the window (`setup`).
pub fn watch(app: &AppHandle) {
    let _ = APP.set(app.clone());
    let window = app
        .get_webview_window(crate::MAIN_WINDOW)
        .and_then(|window| window.hwnd().ok());
    let watching = window.is_some_and(|window| {
        // SAFETY: a window of this thread; the procedure is a function and lives forever.
        unsafe { SetWindowSubclass(window.0.cast(), Some(procedure), 1, 0) != 0 }
    });
    if !watching {
        eprintln!("the app cannot delay the end of the session");
    }
}
