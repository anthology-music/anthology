//! The tray icon with its menu, and on macOS the menu of the app. The interface names the
//! entries (`tray_state`); until it does, they are English.

use serde::Deserialize;
use tauri::{
    menu::{Menu, MenuItem, PredefinedMenuItem},
    tray::TrayIconBuilder,
    App, AppHandle, Emitter, Manager, Wry,
};

use crate::{lifecycle, show_main_window};

const SHOW: &str = "show";
const PLAY_PAUSE: &str = "playPause";
const NEXT: &str = "next";
const QUIT: &str = "quit";

#[derive(Deserialize)]
pub struct Labels {
    show: String,
    play: String,
    pause: String,
    next: String,
    quit: String,
}

/// The entries the interface changes.
pub struct Entries {
    show: MenuItem<Wry>,
    play_pause: MenuItem<Wry>,
    next: MenuItem<Wry>,
    quit: MenuItem<Wry>,
    /// "Quit" of the menu of the app (macOS only).
    app_quit: Option<MenuItem<Wry>>,
}

impl Entries {
    pub fn set(&self, can_play: bool, playing: bool, labels: &Labels) -> tauri::Result<()> {
        self.show.set_text(&labels.show)?;
        self.play_pause
            .set_text(if playing { &labels.pause } else { &labels.play })?;
        self.play_pause.set_enabled(can_play)?;
        self.next.set_text(&labels.next)?;
        self.next.set_enabled(can_play)?;
        self.quit.set_text(&labels.quit)?;
        if let Some(app_quit) = &self.app_quit {
            app_quit.set_text(&labels.quit)?;
        }
        Ok(())
    }
}

/// The menu of macOS with a "Quit" of our own: the system's one ends the app at once. Cut,
/// copy and paste work only with the entries of "Edit".
#[cfg(target_os = "macos")]
fn app_menu(app: &App) -> tauri::Result<Option<MenuItem<Wry>>> {
    use tauri::menu::Submenu;

    let quit = MenuItem::with_id(app, QUIT, "Quit", true, Some("CmdOrCtrl+Q"))?;
    let separator = || PredefinedMenuItem::separator(app);
    let application = Submenu::with_items(
        app,
        "Anthology",
        true,
        &[
            &PredefinedMenuItem::about(app, None, None)?,
            &separator()?,
            &PredefinedMenuItem::services(app, None)?,
            &separator()?,
            &PredefinedMenuItem::hide(app, None)?,
            &PredefinedMenuItem::hide_others(app, None)?,
            &PredefinedMenuItem::show_all(app, None)?,
            &separator()?,
            &quit,
        ],
    )?;
    let edit = Submenu::with_items(
        app,
        "Edit",
        true,
        &[
            &PredefinedMenuItem::undo(app, None)?,
            &PredefinedMenuItem::redo(app, None)?,
            &separator()?,
            &PredefinedMenuItem::cut(app, None)?,
            &PredefinedMenuItem::copy(app, None)?,
            &PredefinedMenuItem::paste(app, None)?,
            &PredefinedMenuItem::select_all(app, None)?,
        ],
    )?;
    let window = Submenu::with_items(
        app,
        "Window",
        true,
        &[
            &PredefinedMenuItem::minimize(app, None)?,
            &PredefinedMenuItem::maximize(app, None)?,
            &PredefinedMenuItem::fullscreen(app, None)?,
            &separator()?,
            &PredefinedMenuItem::close_window(app, None)?,
        ],
    )?;
    app.set_menu(Menu::with_items(app, &[&application, &edit, &window])?)?;
    Ok(Some(quit))
}

#[cfg(not(target_os = "macos"))]
fn app_menu(_app: &App) -> tauri::Result<Option<MenuItem<Wry>>> {
    Ok(None)
}

/// Creates the menus and the icon. Some desktops show no tray icon; starting the app again
/// shows the window there.
pub fn create(app: &App) -> tauri::Result<()> {
    let show = MenuItem::with_id(app, SHOW, "Show", true, None::<&str>)?;
    let play_pause = MenuItem::with_id(app, PLAY_PAUSE, "Play", false, None::<&str>)?;
    let next = MenuItem::with_id(app, NEXT, "Next", false, None::<&str>)?;
    let quit = MenuItem::with_id(app, QUIT, "Quit", true, None::<&str>)?;
    let menu = Menu::with_items(
        app,
        &[
            &show,
            &play_pause,
            &next,
            &PredefinedMenuItem::separator(app)?,
            &quit,
        ],
    )?;
    let app_quit = app_menu(app)?;
    let mut tray = TrayIconBuilder::new().menu(&menu).tooltip("Anthology");
    if let Some(icon) = app.default_window_icon() {
        tray = tray.icon(icon.clone());
    }
    tray.build(app)?;
    app.manage(Entries {
        show,
        play_pause,
        next,
        quit,
        app_quit,
    });
    Ok(())
}

#[derive(Clone, serde::Serialize)]
struct Action {
    action: &'static str,
}

/// An entry of one of the menus was chosen.
pub fn chosen(app: &AppHandle, id: &str) {
    let action = match id {
        SHOW => return show_main_window(app),
        QUIT => return lifecycle::quit_requested(app),
        PLAY_PAUSE => PLAY_PAUSE,
        NEXT => NEXT,
        _ => return,
    };
    // Nothing to do if nobody listens.
    let _ = app.emit("tray-action", Action { action });
}
