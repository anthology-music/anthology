use std::{
    collections::HashMap,
    sync::atomic::{AtomicBool, Ordering},
};

use keyring_core::api::{CredentialApi, CredentialStoreApi};

use super::*;
use crate::{config::Server, testing::TempDir};

/// The mock store of `keyring-core`, which can be told to refuse writing and deleting.
struct Failing {
    mock: Arc<keyring_core::mock::Store>,
    set: Arc<AtomicBool>,
    delete: Arc<AtomicBool>,
}

struct FailingCred {
    entry: Entry,
    set: Arc<AtomicBool>,
    delete: Arc<AtomicBool>,
}

fn locked() -> Error {
    Error::NoStorageAccess("locked".into())
}

impl CredentialStoreApi for Failing {
    fn vendor(&self) -> String {
        "test".into()
    }

    fn id(&self) -> String {
        "test".into()
    }

    fn build(
        &self,
        service: &str,
        user: &str,
        _: Option<&HashMap<&str, &str>>,
    ) -> keyring_core::Result<Entry> {
        Ok(Entry::new_with_credential(Arc::new(FailingCred {
            entry: self.mock.build(service, user, None)?,
            set: self.set.clone(),
            delete: self.delete.clone(),
        })))
    }

    fn as_any(&self) -> &dyn std::any::Any {
        self
    }
}

impl CredentialApi for FailingCred {
    fn set_secret(&self, secret: &[u8]) -> keyring_core::Result<()> {
        if self.set.load(Ordering::SeqCst) {
            return Err(locked());
        }
        self.entry.set_secret(secret)
    }

    fn get_secret(&self) -> keyring_core::Result<Vec<u8>> {
        self.entry.get_secret()
    }

    fn delete_credential(&self) -> keyring_core::Result<()> {
        if self.delete.load(Ordering::SeqCst) {
            return Err(locked());
        }
        self.entry.delete_credential()
    }

    fn get_credential(&self) -> keyring_core::Result<Option<Arc<keyring_core::Credential>>> {
        Ok(None)
    }

    fn get_specifiers(&self) -> Option<(String, String)> {
        None
    }

    fn as_any(&self) -> &dyn std::any::Any {
        self
    }
}

struct Setup {
    folder: TempDir,
    config: ConfigFile,
    credentials: Credentials,
    store: Arc<CredentialStore>,
    mock: Arc<keyring_core::mock::Store>,
    refuse_set: Arc<AtomicBool>,
    refuse_delete: Arc<AtomicBool>,
}

impl Setup {
    fn new() -> Self {
        let folder = TempDir::new("credentials");
        let config = ConfigFile::new(folder.path().join("server.json"));
        config
            .set_server(Some(&server("https://one.test")))
            .unwrap();
        let mock = keyring_core::mock::Store::new().unwrap();
        let refuse_set = Arc::new(AtomicBool::new(false));
        let refuse_delete = Arc::new(AtomicBool::new(false));
        let store: Arc<CredentialStore> = Arc::new(Failing {
            mock: mock.clone(),
            set: refuse_set.clone(),
            delete: refuse_delete.clone(),
        });
        let shared = store.clone();
        Self {
            folder,
            config,
            credentials: Credentials::new(move || Ok(shared.clone())),
            store,
            mock,
            refuse_set,
            refuse_delete,
        }
    }

    /// The same store as a new start of the app sees it.
    fn restarted(&self) -> Credentials {
        let store: Arc<CredentialStore> = self.store.clone();
        Credentials::new(move || Ok(store.clone()))
    }

    fn get(&self) -> Option<String> {
        self.credentials.get(&self.config).value
    }

    fn stored(&self, server: &str) -> Option<String> {
        self.mock
            .build(SERVICE, server, None)
            .unwrap()
            .get_password()
            .ok()
    }

    fn file(&self) -> String {
        std::fs::read_to_string(self.folder.path().join("server.json")).unwrap()
    }
}

fn server(url: &str) -> Server {
    Server {
        url: url.into(),
        device_id: None,
        insecure_confirmed: false,
    }
}

#[test]
fn stores_reads_and_deletes_the_entry_of_the_configured_server() {
    let setup = Setup::new();
    assert_eq!(
        setup.credentials.get(&setup.config),
        Secret {
            value: None,
            available: true
        }
    );
    setup.credentials.set(&setup.config, "token-1").unwrap();
    assert_eq!(setup.get().as_deref(), Some("token-1"));
    assert_eq!(setup.stored("https://one.test").as_deref(), Some("token-1"));
    assert!(!setup.file().contains("token-1"));

    setup
        .config
        .set_server(Some(&server("https://two.test")))
        .unwrap();
    assert_eq!(setup.get(), None);

    setup
        .config
        .set_server(Some(&server("https://one.test")))
        .unwrap();
    setup.credentials.delete(&setup.config).unwrap();
    assert_eq!(setup.get(), None);
    assert_eq!(setup.stored("https://one.test"), None);
    // Deleting what is not there is no failure.
    setup.credentials.delete(&setup.config).unwrap();
}

#[test]
fn without_a_store_nothing_is_kept_and_nothing_written() {
    let folder = TempDir::new("no-store");
    let config = ConfigFile::new(folder.path().join("server.json"));
    config
        .set_server(Some(&server("https://one.test")))
        .unwrap();
    let credentials = Credentials::new(|| Err(locked()));
    assert_eq!(
        credentials.get(&config),
        Secret {
            value: None,
            available: false
        }
    );
    assert_eq!(
        credentials.set(&config, "token-1"),
        Err(Failure::UNAVAILABLE)
    );
    let file = std::fs::read_to_string(folder.path().join("server.json")).unwrap();
    assert!(!file.contains("token-1"));
}

#[test]
fn a_failed_write_deletes_the_outdated_sign_in() {
    let setup = Setup::new();
    setup.credentials.set(&setup.config, "old").unwrap();
    setup.refuse_set.store(true, Ordering::SeqCst);
    assert_eq!(
        setup.credentials.set(&setup.config, "new"),
        Err(Failure::UNAVAILABLE)
    );
    assert_eq!(setup.stored("https://one.test"), None);
    assert!(!setup.config.is_sign_in_invalid("https://one.test"));
}

#[test]
fn an_entry_that_cannot_be_deleted_is_ignored_until_the_next_successful_write() {
    let setup = Setup::new();
    setup.credentials.set(&setup.config, "old").unwrap();
    setup.refuse_set.store(true, Ordering::SeqCst);
    setup.refuse_delete.store(true, Ordering::SeqCst);
    assert_eq!(
        setup.credentials.set(&setup.config, "new"),
        Err(Failure::UNAVAILABLE)
    );
    assert_eq!(setup.stored("https://one.test").as_deref(), Some("old"));
    // This process keeps the new one; the next start finds none.
    assert_eq!(setup.get().as_deref(), Some("new"));
    let restarted = setup.restarted();
    assert_eq!(restarted.get(&setup.config).value, None);
    // The mark outlives a change of the server and back.
    setup.config.set_server(None).unwrap();
    setup
        .config
        .set_server(Some(&server("https://one.test")))
        .unwrap();
    assert_eq!(restarted.get(&setup.config).value, None);

    setup.refuse_set.store(false, Ordering::SeqCst);
    setup.credentials.set(&setup.config, "next").unwrap();
    assert_eq!(setup.get().as_deref(), Some("next"));
}

#[test]
fn signing_out_with_a_locked_store_marks_the_entry_and_succeeds() {
    let setup = Setup::new();
    setup.credentials.set(&setup.config, "old").unwrap();
    setup.refuse_delete.store(true, Ordering::SeqCst);
    assert_eq!(setup.credentials.delete(&setup.config), Ok(()));
    assert_eq!(setup.get(), None);
}

#[cfg(unix)]
#[test]
fn signing_out_fails_only_if_the_mark_cannot_be_written_either() {
    use std::os::unix::fs::PermissionsExt;

    let setup = Setup::new();
    setup.credentials.set(&setup.config, "old").unwrap();
    setup.refuse_delete.store(true, Ordering::SeqCst);
    let folder = setup.folder.path();
    std::fs::set_permissions(folder, std::fs::Permissions::from_mode(0o500)).unwrap();
    let writable = std::fs::File::create(folder.join("probe")).is_ok();
    let result = setup.credentials.delete(&setup.config);
    std::fs::set_permissions(folder, std::fs::Permissions::from_mode(0o700)).unwrap();
    // The administrator may write anywhere, as in the build container.
    let expected = if writable {
        Ok(())
    } else {
        Err(Failure::WRITE_FAILED)
    };
    assert_eq!(result, expected);
}

/// The real store of the system: an unlocked Secret Service in the container of
/// tools/desktop-check, Keychain and Credential Manager on the runners of CI.
#[test]
#[ignore = "writes to the credential store of this system: for CI and the container"]
fn the_system_store_keeps_the_sign_in() {
    let folder = TempDir::new("system-store");
    let config = ConfigFile::new(folder.path().join("server.json"));
    config
        .set_server(Some(&server("https://store-test.invalid")))
        .unwrap();
    let credentials = Credentials::system();
    credentials.set(&config, "not-a-real-token").unwrap();
    // A second instance, as after a restart.
    let restarted = Credentials::system();
    assert_eq!(
        restarted.get(&config),
        Secret {
            value: Some("not-a-real-token".into()),
            available: true
        }
    );
    restarted.delete(&config).unwrap();
    assert_eq!(restarted.get(&config).value, None);
}

#[test]
fn without_a_store_the_sign_in_stays_in_memory_until_the_app_ends() {
    let folder = TempDir::new("memory");
    let config = ConfigFile::new(folder.path().join("server.json"));
    config
        .set_server(Some(&server("https://one.test")))
        .unwrap();
    let credentials = Credentials::new(|| Err(locked()));
    assert_eq!(
        credentials.set(&config, "token-1"),
        Err(Failure::UNAVAILABLE)
    );
    // As after the interface was loaded afresh.
    assert_eq!(
        credentials.get(&config),
        Secret {
            value: Some("token-1".into()),
            available: false
        }
    );
    // Another server never gets it.
    config
        .set_server(Some(&server("https://two.test")))
        .unwrap();
    assert_eq!(credentials.get(&config).value, None);
    config
        .set_server(Some(&server("https://one.test")))
        .unwrap();
    // Signing out forgets it.
    credentials.delete(&config).unwrap();
    assert_eq!(credentials.get(&config).value, None);
}
