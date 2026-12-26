//! macOS terminates the app without asking it (logout, "Quit" in the Dock), unless the delegate
//! of the application says to wait. The delegate is Tauri's (tao), which does not; the method
//! is added to it.

use std::{
    ffi::c_char,
    sync::{
        atomic::{AtomicBool, Ordering},
        OnceLock,
    },
};

use objc2::{
    class, ffi, msg_send,
    runtime::{AnyClass, AnyObject, Bool, Imp, Sel},
    sel,
};
use tauri::AppHandle;

// NSApplicationTerminateReply
const TERMINATE_NOW: usize = 1;
const TERMINATE_LATER: usize = 2;

static APP: OnceLock<AppHandle> = OnceLock::new();
/// macOS waits for our answer.
static WAITING: AtomicBool = AtomicBool::new(false);

extern "C-unwind" fn should_terminate(_: &AnyObject, _: Sel, _: *mut AnyObject) -> usize {
    let Some(app) = APP.get() else {
        return TERMINATE_NOW;
    };
    WAITING.store(true, Ordering::SeqCst);
    crate::lifecycle::quit_requested(app);
    TERMINATE_LATER
}

fn application() -> *mut AnyObject {
    // SAFETY: the shared application exists as long as the process.
    unsafe { msg_send![class!(NSApplication), sharedApplication] }
}

/// Runs on the main thread (`setup`).
pub fn watch(app: &AppHandle) {
    let _ = APP.set(app.clone());
    let application = application();
    // SAFETY: the delegate lives as long as the event loop; the method has the signature that
    // the types name (NSUInteger, self, _cmd, NSApplication). Setting the delegate again makes
    // the application ask anew which methods it has.
    unsafe {
        let delegate: *mut AnyObject = msg_send![application, delegate];
        let Some(object) = delegate.as_ref() else {
            eprintln!("the app cannot delay the end of the session");
            return;
        };
        let class = object.class() as *const AnyClass as *mut AnyClass;
        let method: extern "C-unwind" fn(&AnyObject, Sel, *mut AnyObject) -> usize =
            should_terminate;
        let method: Imp = std::mem::transmute(method);
        let types: *const c_char = c"Q@:@".as_ptr();
        let added: Bool =
            ffi::class_addMethod(class, sel!(applicationShouldTerminate:), method, types);
        if !added.as_bool() {
            eprintln!("the app cannot delay the end of the session");
            return;
        }
        let _: () = msg_send![application, setDelegate: delegate];
    }
}

/// Lets macOS go on if it waits for us; `false` if it does not.
pub fn reply(app: &AppHandle) -> bool {
    if !WAITING.swap(false, Ordering::SeqCst) {
        return false;
    }
    app.run_on_main_thread(|| {
        // SAFETY: on the main thread, answering the question asked above.
        unsafe {
            let _: () = msg_send![application(), replyToApplicationShouldTerminate: true];
        }
    })
    .is_ok()
}
