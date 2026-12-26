//! `server.json` in the app's configuration folder: which server the app belongs to, its device
//! ID there and the servers whose stored sign-in is invalid. No secrets.

use std::{
    fs,
    io::ErrorKind,
    path::PathBuf,
    sync::{Mutex, PoisonError},
};

use serde::{Deserialize, Serialize};

use crate::failure::Failure;

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Server {
    pub url: String,
    pub device_id: Option<String>,
    pub insecure_confirmed: bool,
}

#[derive(Debug, Default, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", default)]
struct Content {
    #[serde(skip_serializing_if = "Option::is_none")]
    server: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    device_id: Option<String>,
    insecure_confirmed: bool,
    /// The installer of an update is about to start the app again, with the same arguments.
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    updating: bool,
    /// Servers whose entry in the credential store could be neither replaced nor deleted.
    #[serde(skip_serializing_if = "Vec::is_empty")]
    invalid_sign_ins: Vec<String>,
}

pub struct ConfigFile {
    path: PathBuf,
    writing: Mutex<()>,
}

impl ConfigFile {
    pub fn new(path: PathBuf) -> Self {
        Self {
            path,
            writing: Mutex::new(()),
        }
    }

    /// A missing or broken file is an empty one.
    fn read(&self) -> Content {
        let text = match fs::read_to_string(&self.path) {
            Ok(text) => text,
            Err(error) => {
                if error.kind() != ErrorKind::NotFound {
                    eprintln!("cannot read server.json: {}", error.kind());
                }
                return Content::default();
            }
        };
        serde_json::from_str(&text).unwrap_or_else(|_| {
            eprintln!("server.json is broken");
            Content::default()
        })
    }

    fn change(&self, change: impl FnOnce(&mut Content)) -> Result<(), Failure> {
        let _writing = self.writing.lock().unwrap_or_else(PoisonError::into_inner);
        let mut content = self.read();
        change(&mut content);
        let text = serde_json::to_string_pretty(&content).map_err(|_| Failure::WRITE_FAILED)?;
        let temporary = self.path.with_extension("json.new");
        let written = self
            .path
            .parent()
            .map_or(Ok(()), fs::create_dir_all)
            .and_then(|()| fs::write(&temporary, text))
            .and_then(|()| fs::rename(&temporary, &self.path));
        written.map_err(|error| {
            eprintln!("cannot write server.json: {}", error.kind());
            Failure::WRITE_FAILED
        })
    }

    pub fn server(&self) -> Option<Server> {
        let content = self.read();
        let url = content.server?.trim_end_matches('/').to_owned();
        (!url.is_empty()).then_some(Server {
            url,
            device_id: content.device_id,
            insecure_confirmed: content.insecure_confirmed,
        })
    }

    pub fn set_server(&self, server: Option<&Server>) -> Result<(), Failure> {
        self.change(|content| {
            content.server = server.map(|server| server.url.trim_end_matches('/').to_owned());
            content.device_id = server.and_then(|server| server.device_id.clone());
            content.insecure_confirmed = server.is_some_and(|server| server.insecure_confirmed);
        })
    }

    /// Note that the next start is the one after an update, or that it is not.
    pub fn set_updating(&self, updating: bool) -> Result<(), Failure> {
        self.change(|content| content.updating = updating)
    }

    /// Whether this start is the one after an update; asking once clears the note.
    // macOS takes links as events, not from the arguments of a start.
    #[cfg_attr(target_os = "macos", allow(dead_code))]
    pub fn take_updating(&self) -> bool {
        let updating = self.read().updating;
        if updating {
            // Failing keeps the note: the next start drops a link once more.
            let _ = self.set_updating(false);
        }
        updating
    }

    pub fn is_sign_in_invalid(&self, server: &str) -> bool {
        self.read().invalid_sign_ins.iter().any(|url| url == server)
    }

    pub fn set_sign_in_invalid(&self, server: &str, invalid: bool) -> Result<(), Failure> {
        if self.is_sign_in_invalid(server) == invalid {
            return Ok(());
        }
        self.change(|content| {
            content.invalid_sign_ins.retain(|url| url != server);
            if invalid {
                content.invalid_sign_ins.push(server.to_owned());
            }
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::testing::TempDir;

    fn config(folder: &TempDir, content: Option<&str>) -> ConfigFile {
        let path = folder.path().join("sub").join("server.json");
        if let Some(content) = content {
            fs::create_dir_all(path.parent().unwrap()).unwrap();
            fs::write(&path, content).unwrap();
        }
        ConfigFile::new(path)
    }

    #[test]
    fn reads_a_file_with_the_address_only() {
        let folder = TempDir::new("config-check");
        let content = r#"{"server": "http://192.0.2.7:8400/"}"#;
        assert_eq!(
            config(&folder, Some(content)).server(),
            Some(Server {
                url: "http://192.0.2.7:8400".into(),
                device_id: None,
                insecure_confirmed: false,
            })
        );
    }

    #[test]
    fn stores_and_removes_the_server() {
        let folder = TempDir::new("config-write");
        let file = config(&folder, None);
        let server = Server {
            url: "https://music.example.org".into(),
            device_id: Some("device".into()),
            insecure_confirmed: true,
        };
        file.set_server(Some(&server)).unwrap();
        assert_eq!(file.server(), Some(server));
        file.set_server(None).unwrap();
        assert_eq!(file.server(), None);
    }

    #[test]
    fn no_file_no_address_and_broken_content_mean_no_server() {
        for content in [
            None,
            Some("{}"),
            Some(r#"{"server": ""}"#),
            Some("not json"),
        ] {
            let folder = TempDir::new("config-none");
            assert_eq!(config(&folder, content).server(), None);
        }
    }

    #[test]
    fn the_note_of_an_update_is_read_once() {
        let folder = TempDir::new("config-updating");
        let file = config(&folder, None);
        assert!(!file.take_updating());
        file.set_updating(true).unwrap();
        assert!(file.take_updating());
        assert!(!file.take_updating());
    }

    #[test]
    fn answers_in_camel_case() {
        let server = Server {
            url: "https://a.test".into(),
            device_id: None,
            insecure_confirmed: false,
        };
        assert_eq!(
            serde_json::to_value(server).unwrap(),
            serde_json::json!({"url": "https://a.test", "deviceId": null, "insecureConfirmed": false})
        );
    }
}
