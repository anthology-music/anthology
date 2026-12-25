//! `server.json` in the app's configuration folder: which server the app belongs to.

use std::{fs, io::ErrorKind, path::Path};

use serde::Deserialize;

#[derive(Debug, Default, Deserialize)]
struct ServerFile {
    server: Option<String>,
}

/// The stored address of the server, without a trailing slash. A missing or broken file means
/// that no server is stored.
pub fn read_server(path: &Path) -> Option<String> {
    let text = match fs::read_to_string(path) {
        Ok(text) => text,
        Err(error) => {
            if error.kind() != ErrorKind::NotFound {
                eprintln!("cannot read {}: {error}", path.display());
            }
            return None;
        }
    };
    let file: ServerFile = match serde_json::from_str(&text) {
        Ok(file) => file,
        Err(error) => {
            eprintln!("cannot read {}: {error}", path.display());
            return None;
        }
    };
    let server = file.server?.trim_end_matches('/').to_owned();
    (!server.is_empty()).then_some(server)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn read(name: &str, content: Option<&str>) -> Option<String> {
        let path =
            std::env::temp_dir().join(format!("anthology-{}-{name}.json", std::process::id()));
        if let Some(content) = content {
            fs::write(&path, content).unwrap();
        }
        let server = read_server(&path);
        let _ = fs::remove_file(path);
        server
    }

    #[test]
    fn reads_the_address_without_a_trailing_slash() {
        let content = r#"{"server": "https://music.example.org:8400/", "device_id": "x"}"#;
        assert_eq!(
            read("stored", Some(content)).as_deref(),
            Some("https://music.example.org:8400")
        );
    }

    #[test]
    fn no_file_no_address_and_broken_content_mean_no_server() {
        assert_eq!(read("missing", None), None);
        assert_eq!(read("empty", Some("{}")), None);
        assert_eq!(read("blank", Some(r#"{"server": ""}"#)), None);
        assert_eq!(read("broken", Some("not json")), None);
    }
}
