//! `web_data_clear`: removes everything the web engine has stored or cached, and waits until
//! the engine says so. Tauri's own `clear_all_browsing_data` does not wait.

use std::{sync::mpsc, time::Duration};

use tauri::{webview::PlatformWebview, WebviewWindow};

use crate::failure::Failure;

/// An engine that does not answer must not hold up the change of the server.
const LONGEST: Duration = Duration::from_secs(10);

/// Where an engine reports whether it succeeded; dropping it counts as a failure.
type Done = mpsc::Sender<bool>;

/// Blocks until the engine is done: never call it on the main thread, which does the work.
pub fn clear(window: &WebviewWindow) -> Result<(), Failure> {
    let (done, finished) = mpsc::channel();
    window
        .with_webview(move |webview| engine(&webview, done))
        .map_err(|_| Failure::UNAVAILABLE)?;
    match finished.recv_timeout(LONGEST) {
        Ok(true) => Ok(()),
        _ => Err(Failure::UNAVAILABLE),
    }
}

#[cfg(target_os = "linux")]
fn engine(webview: &PlatformWebview, done: Done) {
    use webkit2gtk::{WebContextExt, WebViewExt, WebsiteDataManagerExtManual, WebsiteDataTypes};

    let Some(manager) = webview
        .inner()
        .context()
        .and_then(|context| context.website_data_manager())
    else {
        return;
    };
    manager.clear(
        WebsiteDataTypes::ALL,
        // Everything, however old.
        glib::TimeSpan::from_seconds(0),
        None::<&gio::Cancellable>,
        move |result| {
            let _ = done.send(result.is_ok());
        },
    );
}

#[cfg(target_os = "macos")]
fn engine(webview: &PlatformWebview, done: Done) {
    use objc2::MainThreadMarker;
    use objc2_foundation::NSDate;
    use objc2_web_kit::{WKWebView, WKWebsiteDataStore};

    // `with_webview` runs this on the main thread.
    let Some(main_thread) = MainThreadMarker::new() else {
        return;
    };
    let handler = block2::RcBlock::new(move || {
        let _ = done.send(true);
    });
    // SAFETY: Tauri's pointer to the window's WKWebView, alive during this call.
    unsafe {
        let view: &WKWebView = &*webview.inner().cast();
        let store = view.configuration().websiteDataStore();
        store.removeDataOfTypes_modifiedSince_completionHandler(
            &WKWebsiteDataStore::allWebsiteDataTypes(main_thread),
            &NSDate::dateWithTimeIntervalSince1970(0.0),
            &handler,
        );
    }
}

#[cfg(windows)]
fn engine(webview: &PlatformWebview, done: Done) {
    use webview2_com::{
        ClearBrowsingDataCompletedHandler,
        Microsoft::Web::WebView2::Win32::{ICoreWebView2Profile2, ICoreWebView2_13},
    };
    use windows_core::Interface;

    // SAFETY: calls into WebView2 on its own thread, where `with_webview` runs this.
    let started = unsafe {
        webview
            .controller()
            .CoreWebView2()
            .and_then(|view| view.cast::<ICoreWebView2_13>())
            .and_then(|view| view.Profile())
            .and_then(|profile| profile.cast::<ICoreWebView2Profile2>())
            .and_then(|profile| {
                profile.ClearBrowsingDataAll(&ClearBrowsingDataCompletedHandler::create(Box::new(
                    move |result| {
                        let _ = done.send(result.is_ok());
                        Ok(())
                    },
                )))
            })
    };
    if started.is_err() {
        eprintln!("the web engine cannot clear its data");
    }
}
