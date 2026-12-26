//! The update of the app from its server (spec: client-apps, Updating the app from the server).
//! The server's answer is not signed; what may be installed is decided by the project's
//! signature, which the plugin checks: the key of `tauri.conf.json`, and with
//! `requireSignedVersion` a signed version equal to the announced one, which must be newer than
//! this app's. This module adds what the plugin does not do: the download stays on the server's
//! origin, no redirect is followed, and only an app that can replace itself asks.

use std::{path::Path, time::Duration};

use reqwest::{header, redirect::Policy, Url};
use serde::Serialize;
use tauri::{AppHandle, Runtime};
use tauri_plugin_updater::{Error, Update, UpdaterExt};

use crate::{address, failure::Failure};

const ENDPOINT: &str = "/api/v1/apps/update/";
const CONNECT_TIMEOUT: Duration = Duration::from_secs(5);
/// Silence after which a request counts as broken off.
const READ_TIMEOUT: Duration = Duration::from_secs(60);

/// The package that replaces this app; `None` where the app never installs one.
pub const PACKAGE: Option<&str> = if cfg!(windows) {
    Some("windows-nsis")
} else if cfg!(target_os = "macos") {
    Some("macos-update")
} else {
    None
};

/// Why this app cannot install an update itself.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Blocked {
    /// The system's packages are installed by its own tools.
    Linux,
    /// The connection to the server is not encrypted.
    Insecure,
    /// Started from the disk image or the download folder: it has to be moved first.
    NotInstalled,
}

/// `program` is the app's executable and `home` the user's folder; both matter on macOS only.
pub fn blocked(
    package: Option<&str>,
    server: &str,
    program: &Path,
    home: Option<&Path>,
) -> Option<Blocked> {
    let Some(package) = package else {
        return Some(Blocked::Linux);
    };
    if !server.starts_with("https://") {
        return Some(Blocked::Insecure);
    }
    if package == "macos-update" {
        let applications = [
            Some(Path::new("/Applications").to_path_buf()),
            home.map(|home| home.join("Applications")),
        ];
        if !applications
            .iter()
            .flatten()
            .any(|folder| program.starts_with(folder))
        {
            return Some(Blocked::NotInstalled);
        }
    }
    None
}

fn endpoint(server: &str, package: &str, version: &str) -> Option<Url> {
    let mut url = Url::parse(server)
        .ok()?
        .join(ENDPOINT)
        .ok()?
        .join(package)
        .ok()?;
    // Behind a proxy the server does not know its own address.
    let origin = address::origin(&url);
    url.query_pairs_mut()
        .append_pair("version", version)
        .append_pair("origin", &origin);
    Some(url)
}

/// Whether a download address belongs to the server's origin.
fn same_origin(server: &Url, download: &Url) -> bool {
    download.origin() == server.origin()
        && download.username().is_empty()
        && download.password().is_none()
}

/// A verified update, not yet installed.
pub struct Fetched {
    update: Update,
    bytes: Vec<u8>,
}

impl Fetched {
    pub fn version(&self) -> &str {
        &self.update.version
    }

    /// Hand the package to the system. On Windows this ends the app and does not return.
    /// Blocks, and on macOS needs the main thread to be free: never call it there.
    pub fn install(&self) -> Result<(), Failure> {
        self.update.install(&self.bytes).map_err(|error| {
            // The system's words stay out of the log: they may name addresses.
            eprintln!("the update cannot be installed");
            failure(&error)
        })
    }
}

fn failure(error: &Error) -> Failure {
    match error {
        Error::Minisign(_)
        | Error::Base64(_)
        | Error::SignatureUtf8(_)
        | Error::SignedVersionMismatch { .. }
        | Error::MissingSignedVersion => Failure::UPDATE_REFUSED,
        _ => Failure::UPDATE_FAILED,
    }
}

/// Without the project's key nothing can be verified, so nothing is asked for.
fn has_key<R: Runtime>(app: &AppHandle<R>) -> bool {
    app.config()
        .plugins
        .0
        .get("updater")
        .and_then(|updater| updater.get("pubkey"))
        .and_then(|key| key.as_str())
        .is_some_and(|key| !key.is_empty())
}

/// Ask the server for a newer version of `package` and download it: `None` if there is none.
/// The download is verified; nothing is installed.
pub async fn fetch<R: Runtime>(
    app: &AppHandle<R>,
    server: &str,
    package: &str,
    token: Option<&str>,
    mut progress: impl FnMut(u64, Option<u64>),
) -> Result<Option<Fetched>, Failure> {
    if !has_key(app) {
        return Err(Failure::UPDATE_REFUSED);
    }
    let version = app.package_info().version.to_string();
    let endpoint = endpoint(server, package, &version).ok_or(Failure::UPDATE_FAILED)?;
    let origin = endpoint.clone();
    let exiting = app.clone();
    let mut builder = app
        .updater_builder()
        .endpoints(vec![endpoint])
        .map_err(|error| failure(&error))?
        .configure_client(|client| {
            let client = client
                // A redirect could lead to another origin, or from HTTPS to HTTP.
                .redirect(Policy::none())
                .referer(false)
                .connect_timeout(CONNECT_TIMEOUT)
                .read_timeout(READ_TIMEOUT);
            #[cfg(test)]
            let client = client.no_proxy();
            client
        })
        // Replaces the plugin's own hook, so it has to do its work too.
        .on_before_exit(move || {
            crate::download::PARTIALS.remove();
            exiting.cleanup_before_exit();
        });
    if let Some(token) = token {
        builder = builder
            .header(header::AUTHORIZATION, format!("Bearer {token}"))
            .map_err(|error| failure(&error))?;
    }
    let updater = builder.build().map_err(|error| failure(&error))?;
    let Some(update) = updater.check().await.map_err(|error| failure(&error))? else {
        return Ok(None);
    };
    if !same_origin(&origin, &update.download_url) {
        return Err(Failure::UPDATE_REFUSED);
    }
    let mut received = 0;
    let bytes = update
        .download(
            |chunk, total| {
                received += chunk as u64;
                progress(received, total);
            },
            || {},
        )
        .await
        .map_err(|error| failure(&error))?;
    Ok(Some(Fetched { update, bytes }))
}

#[cfg(test)]
mod tests;
