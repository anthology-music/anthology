use super::*;

#[test]
fn only_windows_and_macos_over_https_replace_themselves() {
    let home = Path::new("/Users/someone");
    let state =
        |package, server, program: &str| blocked(package, server, Path::new(program), Some(home));
    let https = "https://music.example.org";
    let installed = "/Applications/Anthology.app/Contents/MacOS/anthology";

    assert_eq!(state(None, https, installed), Some(Blocked::Linux));
    for package in [Some("windows-nsis"), Some("macos-update")] {
        assert_eq!(
            state(package, "http://192.0.2.7:8400", installed),
            Some(Blocked::Insecure)
        );
        assert_eq!(state(package, https, installed), None);
    }
    let in_home = "/Users/someone/Applications/Anthology.app/Contents/MacOS/anthology";
    assert_eq!(state(Some("macos-update"), https, in_home), None);
    for program in [
        "/Volumes/Anthology/Anthology.app/Contents/MacOS/anthology",
        "/Users/someone/Downloads/Anthology.app/Contents/MacOS/anthology",
        "/private/var/folders/x/AppTranslocation/y/d/Anthology.app/Contents/MacOS/anthology",
        "/ApplicationsElsewhere/Anthology.app/Contents/MacOS/anthology",
    ] {
        assert_eq!(
            state(Some("macos-update"), https, program),
            Some(Blocked::NotInstalled),
            "{program}"
        );
    }
}

#[test]
fn asks_the_stored_origin_with_the_version() {
    assert_eq!(
        endpoint(
            "https://music.example.org:8443",
            "windows-nsis",
            "0.2.0-rc.1"
        )
        .unwrap()
        .as_str(),
        "https://music.example.org:8443/api/v1/apps/update/windows-nsis?version=0.2.0-rc.1&origin=https%3A%2F%2Fmusic.example.org%3A8443"
    );
}

#[test]
fn a_download_stays_on_the_origin_of_the_server() {
    let url = |text: &str| Url::parse(text).unwrap();
    let server = url("https://music.example.org/api/v1/apps/update/x");
    assert!(same_origin(
        &server,
        &url("https://music.example.org:443/media/file?signature=1")
    ));
    for foreign in [
        "http://music.example.org/media/file",
        "https://music.example.org:8443/media/file",
        "https://other.example.org/media/file",
        "https://music.example.org.other.example/media/file",
        "https://user@music.example.org/media/file",
        "file:///etc/passwd",
    ] {
        assert!(!same_origin(&server, &url(foreign)), "{foreign}");
    }
}

/// The plugin itself, run against a local server with the settings the app ships. Debug builds
/// of the plugin allow HTTP, which these servers speak; the app refuses it before (`blocked`).
#[cfg(not(windows))]
mod plugin {
    use std::{
        io::Cursor,
        sync::{Arc, Mutex},
    };

    use base64::{engine::general_purpose::STANDARD, Engine};
    use minisign::{KeyAlgorithm, KeyPair};
    use tauri::test::{mock_builder, mock_context, noop_assets, MockRuntime};

    use super::*;
    use crate::testing::{Answer, Request, TestServer};

    const PACKAGE_ID: &str = "windows-nsis";
    const CONTENT: &str = "the package";
    /// Newer than the version of the mock app, 0.1.0.
    const NEWER: &str = "0.2.0";

    struct Key(KeyPair);

    impl Key {
        fn new() -> Self {
            // What Tauri's CLI signs with and the updater reads.
            Self(KeyPair::generate_unencrypted_keypair(KeyAlgorithm::Ed25519).unwrap())
        }

        /// As `tauri signer generate` writes the `.pub` file.
        fn public(&self) -> String {
            STANDARD.encode(self.0.pk.to_box().unwrap().to_string())
        }

        /// As `tauri signer sign` writes the `.sig` file, with `--app-version` or without.
        fn sign(&self, content: &str, version: Option<&str>) -> String {
            let version =
                version.map_or_else(String::new, |version| format!("\tversion:{version}"));
            let comment = format!("timestamp:1700000000\tfile:package{version}");
            let signature = minisign::sign(
                Some(&self.0.pk),
                &self.0.sk,
                Cursor::new(content.as_bytes()),
                Some(&comment),
                None,
            )
            .unwrap();
            STANDARD.encode(signature.into_string())
        }
    }

    fn app(public_key: &str) -> tauri::App<MockRuntime> {
        let shipped: serde_json::Value =
            serde_json::from_str(include_str!("../../tauri.conf.json")).unwrap();
        let mut updater = shipped["plugins"]["updater"].clone();
        updater["pubkey"] = public_key.into();
        let mut context = mock_context(noop_assets());
        context
            .config_mut()
            .plugins
            .0
            .insert("updater".into(), updater);
        mock_builder()
            .plugin(tauri_plugin_updater::Builder::new().build())
            .build(context)
            .unwrap()
    }

    struct Offer {
        version: &'static str,
        signature: String,
        /// Where the download is, if not on the server itself.
        url: Option<String>,
    }

    /// Answers like the server: the update below `ENDPOINT`, the package below `/file`.
    async fn server(offer: Offer) -> (TestServer, Arc<Mutex<Vec<Request>>>) {
        let own = Arc::new(Mutex::new(String::new()));
        let base = own.clone();
        let seen = Arc::new(Mutex::new(Vec::new()));
        let log = seen.clone();
        let server = TestServer::plain(move |request| {
            log.lock().unwrap().push(request.clone());
            if request.path.starts_with(ENDPOINT) {
                let url = offer
                    .url
                    .clone()
                    .unwrap_or_else(|| format!("{}/file", base.lock().unwrap()));
                let body = serde_json::json!({
                    "version": offer.version,
                    "url": url,
                    "signature": offer.signature,
                });
                Answer::new(200, &body.to_string()).header("Content-Type", "application/json")
            } else {
                Answer::new(200, CONTENT)
            }
        })
        .await;
        *own.lock().unwrap() = server.url("http");
        (server, seen)
    }

    async fn run(app: &tauri::App<MockRuntime>, server: &str) -> Result<Option<String>, Failure> {
        fetch(app.handle(), server, PACKAGE_ID, Some("token"), |_, _| {})
            .await
            .map(|fetched| {
                fetched.map(|fetched| {
                    assert_eq!(fetched.bytes, CONTENT.as_bytes());
                    fetched.version().to_owned()
                })
            })
    }

    async fn offered(key: &Key, offer: Offer) -> (Result<Option<String>, Failure>, Vec<Request>) {
        let app = app(&key.public());
        let (server, seen) = server(offer).await;
        let outcome = run(&app, &server.url("http")).await;
        let seen = seen.lock().unwrap().clone();
        (outcome, seen)
    }

    fn offer(version: &'static str, signature: String) -> Offer {
        Offer {
            version,
            signature,
            url: None,
        }
    }

    fn downloaded(requests: &[Request]) -> bool {
        requests.iter().any(|request| request.path == "/file")
    }

    #[tokio::test]
    async fn downloads_a_newer_signed_version_with_the_token() {
        let key = Key::new();
        let signature = key.sign(CONTENT, Some(NEWER));
        let (outcome, requests) = offered(&key, offer(NEWER, signature)).await;
        assert_eq!(outcome, Ok(Some(NEWER.to_owned())));
        assert!(requests[0]
            .path
            .starts_with("/api/v1/apps/update/windows-nsis?version=0.1.0&origin=http%3A%2F%2F"));
        assert!(requests
            .iter()
            .all(|request| request.authorization.as_deref() == Some("Bearer token")));
        assert!(downloaded(&requests));
    }

    #[tokio::test]
    async fn refuses_a_wrong_signature() {
        let key = Key::new();
        for signature in [
            // Another key, changed content, and no signature at all.
            Key::new().sign(CONTENT, Some(NEWER)),
            key.sign("another package", Some(NEWER)),
            STANDARD.encode("nonsense"),
            String::new(),
        ] {
            let (outcome, _) = offered(&key, offer(NEWER, signature)).await;
            assert_eq!(outcome, Err(Failure::UPDATE_REFUSED));
        }
    }

    #[tokio::test]
    async fn refuses_an_older_package_under_a_newer_number_and_a_signature_without_a_version() {
        let key = Key::new();
        for version in [Some("0.0.9"), Some("0.1.0"), None] {
            let signature = key.sign(CONTENT, version);
            let (outcome, _) = offered(&key, offer(NEWER, signature)).await;
            assert_eq!(outcome, Err(Failure::UPDATE_REFUSED), "{version:?}");
        }
    }

    #[tokio::test]
    async fn never_installs_an_older_or_the_same_version() {
        let key = Key::new();
        for version in ["0.0.9", "0.1.0", "0.1.0-rc.1"] {
            let signature = key.sign(CONTENT, Some(version));
            let (outcome, requests) = offered(&key, offer(version, signature)).await;
            assert_eq!(outcome, Ok(None), "{version}");
            assert!(!downloaded(&requests));
        }
    }

    #[tokio::test]
    async fn downloads_nothing_from_another_origin() {
        let key = Key::new();
        let (other, seen) = server(offer(NEWER, String::new())).await;
        let foreign = Offer {
            url: Some(format!("{}/file", other.url("http"))),
            ..offer(NEWER, key.sign(CONTENT, Some(NEWER)))
        };
        let (outcome, _) = offered(&key, foreign).await;
        assert_eq!(outcome, Err(Failure::UPDATE_REFUSED));
        assert!(seen.lock().unwrap().is_empty());
    }

    #[tokio::test]
    async fn follows_no_redirect() {
        let key = Key::new();
        let app = app(&key.public());
        let (other, seen) = server(offer(NEWER, key.sign(CONTENT, Some(NEWER)))).await;
        let signature = key.sign(CONTENT, Some(NEWER));
        let location = format!("{}/file", other.url("http"));
        // The answer of the update, and the download.
        for redirected in [ENDPOINT, "/file"] {
            let location = location.clone();
            let signature = signature.clone();
            let own = Arc::new(Mutex::new(String::new()));
            let base = own.clone();
            let server = TestServer::plain(move |request| {
                if request.path.starts_with(redirected) {
                    return Answer::new(307, "").header("Location", &location);
                }
                let body = serde_json::json!({
                    "version": NEWER,
                    "url": format!("{}/file", base.lock().unwrap()),
                    "signature": signature,
                });
                Answer::new(200, &body.to_string())
            })
            .await;
            *own.lock().unwrap() = server.url("http");
            assert_eq!(
                run(&app, &server.url("http")).await,
                Err(Failure::UPDATE_FAILED),
                "{redirected}"
            );
        }
        assert!(seen.lock().unwrap().is_empty());
    }

    #[tokio::test]
    async fn without_a_key_of_the_project_nothing_is_asked_for() {
        let key = Key::new();
        let (server, seen) = server(offer(NEWER, key.sign(CONTENT, Some(NEWER)))).await;
        let outcome = run(&app(""), &server.url("http")).await;
        assert_eq!(outcome, Err(Failure::UPDATE_REFUSED));
        assert!(seen.lock().unwrap().is_empty());
    }

    #[tokio::test]
    async fn reports_no_update_and_an_update_that_is_not_there() {
        let key = Key::new();
        let app = app(&key.public());
        let none = TestServer::plain(|_| Answer::new(204, "")).await;
        assert_eq!(run(&app, &none.url("http")).await, Ok(None));
        for status in [401, 404, 409, 500] {
            let failing = TestServer::plain(move |_| Answer::new(status, "")).await;
            assert_eq!(
                run(&app, &failing.url("http")).await,
                Err(Failure::UPDATE_FAILED),
                "{status}"
            );
        }
    }

    #[test]
    fn the_shipped_configuration_requires_a_signed_version() {
        let shipped: serde_json::Value =
            serde_json::from_str(include_str!("../../tauri.conf.json")).unwrap();
        let updater = shipped["plugins"]["updater"].as_object().unwrap();
        assert_eq!(updater["requireSignedVersion"], true);
        assert_eq!(
            updater.keys().collect::<Vec<_>>(),
            ["pubkey", "requireSignedVersion"]
        );
    }
}
