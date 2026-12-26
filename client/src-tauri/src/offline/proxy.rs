//! The address of the file service holds its secret, so it must not be sent to a proxy
//! (ADR 0027). WebKitGTK sends requests for the loopback address to the proxy if the settings of
//! the system name no exception for it. `Engine::refresh` asks the system's resolver and, only if
//! the loopback address does not go direct, gives the web engine settings of its own.
//!
//! Addresses of proxies may hold a password: they are passed on unchanged and never logged.

use std::{collections::HashMap, sync::mpsc, time::Duration};

use gio::prelude::ProxyResolverExt;
use tauri::{AppHandle, Manager};
use tokio::time::Instant;
use webkit2gtk::{
    NetworkProxyMode, NetworkProxySettings, WebContextExt, WebViewExt, WebsiteDataManagerExt,
};

use crate::{failure::Failure, net::Route};

/// How long the resolver has; a script of automatic configuration may wait for the network.
const RESOLVER: Duration = Duration::from_secs(2);
/// How long the main thread has to take the settings.
const MAIN_THREAD: Duration = Duration::from_secs(10);
const DIRECT: &str = "direct://";
/// Never sent to a proxy when the web engine has settings of its own.
const EXCEPTED: &str = "127.0.0.1";

/// The proxies a resolver names for an address, in its order; `Err` if it fails or takes too
/// long.
type Answer = Result<Vec<String>, ()>;

/// What the web engine is to use.
#[derive(Clone, PartialEq, Eq)]
pub enum Settings {
    /// The system's own, which it has from the start.
    System,
    /// One proxy (or none) for everything but the loopback address.
    Own { proxy: Option<String> },
}

fn goes_direct(answer: &Answer) -> bool {
    matches!(answer, Ok(proxies)
        if !proxies.is_empty() && proxies.iter().all(|proxy| proxy == DIRECT))
}

/// The proxy a resolver's answer names for an address; `None` if it says nothing.
fn named(answer: &Answer) -> Option<Option<String>> {
    let first = answer.as_ref().ok()?.first()?;
    Some((first != DIRECT).then(|| first.clone()))
}

/// From the resolver's answers for the loopback address and for the server (which counts only if
/// the first does not go direct), and the last proxy known for this server.
pub fn decide(loopback: &Answer, server: &Answer, known: Option<&str>) -> Settings {
    if goes_direct(loopback) {
        return Settings::System;
    }
    let proxy = match named(loopback).and_then(|_| named(server)) {
        Some(proxy) => proxy,
        // A resolver without a network must not keep offline content from playing.
        None => known.map(str::to_owned),
    };
    Settings::Own { proxy }
}

/// Ask the resolver off the main thread, until `deadline`.
async fn within(deadline: Instant, lookup: impl FnOnce() -> Answer + Send + 'static) -> Answer {
    let lookup = tokio::task::spawn_blocking(lookup);
    match tokio::time::timeout_at(deadline, lookup).await {
        Ok(Ok(answer)) => answer,
        _ => Err(()),
    }
}

async fn ask(deadline: Instant, uri: String) -> Answer {
    within(deadline, move || {
        gio::ProxyResolver::default()
            .lookup(&uri, None::<&gio::Cancellable>)
            .map(|proxies| proxies.iter().map(ToString::to_string).collect())
            .map_err(|_| ())
    })
    .await
}

/// How the native part reaches the server: it knows only the proxy of the environment by itself.
pub async fn route(server: &str) -> Route {
    route_of(&ask(Instant::now() + RESOLVER, server.to_owned()).await)
}

fn route_of(answer: &Answer) -> Route {
    match named(answer) {
        Some(None) => Route::Direct,
        // The system's name for a SOCKS proxy of any version; the server's name goes to it.
        Some(Some(proxy)) => Route::Proxy(match proxy.strip_prefix("socks://") {
            Some(rest) => format!("socks5h://{rest}"),
            None => proxy,
        }),
        None => Route::Default,
    }
}

/// Returns once the web engine has the settings.
async fn apply(app: &AppHandle, settings: Settings) -> Result<(), Failure> {
    let window = app
        .get_webview_window(crate::MAIN_WINDOW)
        .ok_or(Failure::UNAVAILABLE)?;
    let (done, finished) = mpsc::channel();
    window
        .with_webview(move |webview| {
            let Some(manager) = webview
                .inner()
                .context()
                .and_then(|context| context.website_data_manager())
            else {
                return;
            };
            match settings {
                Settings::System => {
                    manager.set_network_proxy_settings(NetworkProxyMode::Default, None);
                }
                Settings::Own { proxy } => {
                    let mut own = NetworkProxySettings::new(proxy.as_deref(), &[EXCEPTED]);
                    manager.set_network_proxy_settings(NetworkProxyMode::Custom, Some(&mut own));
                }
            }
            let _ = done.send(());
        })
        .map_err(|_| Failure::UNAVAILABLE)?;
    tokio::task::spawn_blocking(move || finished.recv_timeout(MAIN_THREAD))
        .await
        .ok()
        .and_then(Result::ok)
        .ok_or(Failure::UNAVAILABLE)
}

/// What the web engine has been given. Behind one lock, so that one refresh runs at a time.
pub struct Engine {
    /// `None` after a failure: the next refresh sets it again.
    applied: Option<Settings>,
    /// The port of the file service, once its address was handed out.
    port: Option<u16>,
    /// The last proxy the resolver named for each server.
    known: HashMap<String, Option<String>>,
}

impl Default for Engine {
    fn default() -> Self {
        Self {
            applied: Some(Settings::System),
            port: None,
            known: HashMap::new(),
        }
    }
}

impl Engine {
    /// The port of the file service, whose address is about to be handed out.
    pub fn serves(&mut self, port: u16) {
        self.port = Some(port);
    }

    /// Whether the web engine has, or may have, settings of its own.
    pub fn overrides(&self) -> bool {
        self.applied != Some(Settings::System)
    }

    /// The settings for `server` after these answers, if they differ from what is applied:
    /// the web engine may cut running requests when its proxy changes.
    fn change(&mut self, server: &str, loopback: &Answer, answer: &Answer) -> Option<Settings> {
        if !goes_direct(loopback) {
            if let Some(proxy) = named(answer) {
                self.known.insert(server.to_owned(), proxy);
            }
        }
        let known = self.known.get(server).and_then(Option::as_deref);
        let wanted = decide(loopback, answer, known);
        (self.applied.as_ref() != Some(&wanted)).then_some(wanted)
    }

    /// Makes sure that the web engine sends nothing for the file service to a proxy, and reaches
    /// `server` as the system says. Nothing to do before an address was handed out. Fails only if
    /// the settings cannot be applied.
    pub async fn refresh(&mut self, app: &AppHandle, server: &str) -> Result<(), Failure> {
        let Some(port) = self.port else {
            return Ok(());
        };
        let deadline = Instant::now() + RESOLVER;
        // Never with the secret: a resolver may be another process.
        let loopback = ask(deadline, format!("http://127.0.0.1:{port}/")).await;
        let answer = if goes_direct(&loopback) {
            Ok(Vec::new())
        } else {
            ask(deadline, server.to_owned()).await
        };
        if let Some(settings) = self.change(server, &loopback, &answer) {
            self.applied = None;
            apply(app, settings.clone()).await?;
            self.applied = Some(settings);
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests;
