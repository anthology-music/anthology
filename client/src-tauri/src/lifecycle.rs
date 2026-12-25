//! Closing and quitting (spec: client-apps, Playback with a closed window). Every way out tells
//! the interface, which stops playback on this computer, reports the position and then hides
//! the window or ends the app. The app ends by itself if the interface does not answer in time.

use std::{
    sync::{Arc, Mutex, MutexGuard, PoisonError},
    thread,
    time::Duration,
};

use tauri::{AppHandle, Emitter, Manager};

use crate::{download, session_end};

/// How long the interface has for its way out.
const LIMIT: Duration = Duration::from_secs(2);
/// How long the app may take to end before the process is stopped.
const LAST_RESORT: Duration = Duration::from_secs(1);

/// A time limit that is running or not.
#[derive(Default, Clone)]
struct Limit(Arc<Mutex<State>>);

#[derive(Default)]
struct State {
    /// Which run of the limit is the current one.
    run: u64,
    armed: bool,
}

impl Limit {
    fn state(&self) -> MutexGuard<'_, State> {
        self.0.lock().unwrap_or_else(PoisonError::into_inner)
    }

    /// Call `expired` after `after`, unless cancelled. A running limit keeps its end, so that
    /// asking again does not extend it.
    fn arm(&self, after: Duration, expired: impl FnOnce() + Send + 'static) {
        let run = {
            let mut state = self.state();
            if state.armed {
                return;
            }
            state.armed = true;
            state.run += 1;
            state.run
        };
        let limit = self.clone();
        thread::spawn(move || {
            thread::sleep(after);
            let due = {
                let mut state = limit.state();
                let due = state.armed && state.run == run;
                if due {
                    state.armed = false;
                }
                due
            };
            if due {
                expired();
            }
        });
    }

    fn cancel(&self) {
        self.state().armed = false;
    }
}

/// The limits of the two events: hiding the window answers a close request only.
#[derive(Default)]
pub struct Lifecycle {
    close: Limit,
    quit: Limit,
}

/// The user closes the window, which stays until the interface decides.
pub fn close_requested(app: &AppHandle) {
    let expired = app.clone();
    app.state::<Lifecycle>()
        .close
        .arm(LIMIT, move || end(&expired));
    // The limit ends the app if nobody listens.
    let _ = app.emit("close-requested", ());
}

/// Tray, Cmd+Q, end of the session.
pub fn quit_requested(app: &AppHandle) {
    let expired = app.clone();
    app.state::<Lifecycle>()
        .quit
        .arm(LIMIT, move || end(&expired));
    let _ = app.emit("quit-requested", ());
}

/// The interface keeps the app running: the close request is answered.
pub fn kept_open(app: &AppHandle) {
    app.state::<Lifecycle>().close.cancel();
}

/// Ends the app now.
pub fn end(app: &AppHandle) {
    let lifecycle = app.state::<Lifecycle>();
    lifecycle.close.cancel();
    lifecycle.quit.cancel();
    download::PARTIALS.remove();
    thread::spawn(|| {
        thread::sleep(LAST_RESORT);
        // Only reached if the main loop no longer answers.
        std::process::exit(0);
    });
    session_end::finish(app);
}

#[cfg(test)]
mod tests {
    use std::sync::mpsc;

    use super::*;

    const SHORT: Duration = Duration::from_millis(50);
    const LONG: Duration = Duration::from_millis(500);

    #[test]
    fn a_limit_expires_once() {
        let limit = Limit::default();
        let (sent, expired) = mpsc::channel();
        limit.arm(SHORT, move || sent.send(()).unwrap());
        assert!(expired.recv_timeout(LONG).is_ok());
        assert!(expired.recv_timeout(SHORT * 2).is_err());
    }

    #[test]
    fn a_cancelled_limit_does_not_expire_and_can_run_again() {
        let limit = Limit::default();
        let (sent, expired) = mpsc::channel();
        let first = sent.clone();
        limit.arm(SHORT, move || first.send(1).unwrap());
        limit.cancel();
        limit.arm(SHORT * 3, move || sent.send(2).unwrap());
        // The cancelled run does not end the new one early.
        assert_eq!(expired.recv_timeout(LONG), Ok(2));
    }

    #[test]
    fn asking_again_does_not_extend_a_running_limit() {
        let limit = Limit::default();
        let (sent, expired) = mpsc::channel();
        let first = sent.clone();
        limit.arm(SHORT, move || first.send(1).unwrap());
        limit.arm(LONG * 4, move || sent.send(2).unwrap());
        assert_eq!(expired.recv_timeout(LONG), Ok(1));
        assert!(expired.recv_timeout(SHORT).is_err());
    }
}
