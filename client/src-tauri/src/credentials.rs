//! The sign-in in the credential store of the system. The entry is named after the configured
//! server, never by the interface. Nothing here writes the secret anywhere else; a sign-in the
//! store does not take stays in memory, until the app ends.

use std::sync::{Arc, Mutex, MutexGuard, PoisonError};

use keyring_core::{CredentialStore, Entry, Error};
use serde::Serialize;

use crate::{config::ConfigFile, failure::Failure};

const SERVICE: &str = "io.github.anthology-music.anthology";

type Open = Box<dyn Fn() -> keyring_core::Result<Arc<CredentialStore>> + Send>;

#[derive(Debug, PartialEq, Eq, Serialize)]
pub struct Secret {
    pub value: Option<String>,
    pub available: bool,
}

/// One secret operation at a time; the store is opened when first needed and again after it
/// could not be.
pub struct Credentials {
    inner: Mutex<Inner>,
}

struct Inner {
    open: Open,
    store: Option<Arc<CredentialStore>>,
    /// The server and the sign-in that the store did not take: the interface is loaded afresh
    /// after connecting to a server, which must not end a sign-in that cannot be kept.
    unkept: Option<(String, String)>,
}

impl Inner {
    fn entry(&mut self, server: &str) -> keyring_core::Result<Entry> {
        if self.store.is_none() {
            self.store = Some((self.open)()?);
        }
        let store = self.store.as_ref().expect("opened above");
        // On Windows the default would copy the entry to other computers of a domain, which
        // would then present the same token.
        #[cfg(windows)]
        let modifiers = Some(std::collections::HashMap::from([("persistence", "Local")]));
        #[cfg(not(windows))]
        let modifiers: Option<std::collections::HashMap<&str, &str>> = None;
        store.build(SERVICE, server, modifiers.as_ref())
    }
}

impl Credentials {
    pub fn new(
        open: impl Fn() -> keyring_core::Result<Arc<CredentialStore>> + Send + 'static,
    ) -> Self {
        Self {
            inner: Mutex::new(Inner {
                open: Box::new(open),
                store: None,
                unkept: None,
            }),
        }
    }

    /// The credential store of this system.
    pub fn system() -> Self {
        Self::new(open_system_store)
    }

    fn lock(&self) -> MutexGuard<'_, Inner> {
        self.inner.lock().unwrap_or_else(PoisonError::into_inner)
    }

    pub fn get(&self, config: &ConfigFile) -> Secret {
        let mut inner = self.lock();
        let server = config.server().map(|server| server.url);
        if let Some((of, value)) = &inner.unkept {
            if server.as_deref() == Some(of) {
                return Secret {
                    value: Some(value.clone()),
                    available: false,
                };
            }
        }
        // Without a server there is nothing to read; asking still says whether a store exists.
        let read = inner
            .entry(server.as_deref().unwrap_or("none"))
            .and_then(|entry| entry.get_password());
        let available = matches!(
            read,
            Ok(_) | Err(Error::NoEntry) | Err(Error::BadEncoding(_))
        );
        let value = match (read, server) {
            (Ok(value), Some(server)) if !config.is_sign_in_invalid(&server) => Some(value),
            _ => None,
        };
        if !available {
            eprintln!("the credential store cannot be read");
        }
        Secret { value, available }
    }

    /// Store the sign-in. If that fails, the old one must not be used again.
    pub fn set(&self, config: &ConfigFile, value: &str) -> Result<(), Failure> {
        let mut inner = self.lock();
        let server = config.server().ok_or(Failure::UNAVAILABLE)?.url;
        let written = inner
            .entry(&server)
            .and_then(|entry| entry.set_password(value));
        // The mark goes only after the new value is in place.
        if written.is_ok() && config.set_sign_in_invalid(&server, false).is_ok() {
            inner.unkept = None;
            return Ok(());
        }
        eprintln!("the sign-in cannot be stored");
        if forget(&mut inner, config, &server).is_err() {
            eprintln!("the outdated sign-in could not be marked either");
        }
        inner.unkept = Some((server, value.to_owned()));
        Err(Failure::UNAVAILABLE)
    }

    pub fn delete(&self, config: &ConfigFile) -> Result<(), Failure> {
        let mut inner = self.lock();
        inner.unkept = None;
        match config.server() {
            Some(server) => forget(&mut inner, config, &server.url),
            None => Ok(()),
        }
    }
}

/// Delete the entry; if the store refuses, mark it as invalid.
fn forget(inner: &mut Inner, config: &ConfigFile, server: &str) -> Result<(), Failure> {
    match inner
        .entry(server)
        .and_then(|entry| entry.delete_credential())
    {
        Ok(()) | Err(Error::NoEntry) => {
            // Nothing is left that the mark would have to hide.
            let _ = config.set_sign_in_invalid(server, false);
            Ok(())
        }
        Err(_) => config.set_sign_in_invalid(server, true),
    }
}

#[cfg(target_os = "linux")]
fn open_system_store() -> keyring_core::Result<Arc<CredentialStore>> {
    Ok(zbus_secret_service_keyring_store::Store::new()?)
}

#[cfg(target_os = "macos")]
fn open_system_store() -> keyring_core::Result<Arc<CredentialStore>> {
    // The login keychain. The "protected" store needs a paid signing identity.
    Ok(apple_native_keyring_store::keychain::Store::new()?)
}

#[cfg(windows)]
fn open_system_store() -> keyring_core::Result<Arc<CredentialStore>> {
    Ok(windows_native_keyring_store::Store::new()?)
}

#[cfg(test)]
mod tests;
