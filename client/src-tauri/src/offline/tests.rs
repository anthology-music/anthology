use std::{fs, sync::Arc, time::Duration};

use super::*;
use crate::testing::{Answer, TempDir, TestServer};

const KEY: &str = "0b9c1c52-6a3e-4f0e-9d0b-2f5f3c1e7a10-original";
const PATH: &str = "/api/v1/media/x";

fn offline(root: &TempDir) -> Arc<Offline> {
    let mut offline = Offline::new(root.path().to_owned(), None);
    offline.space.minimum = 0;
    Arc::new(offline)
}

/// A download from `server` that runs until it is stopped, once it has asked.
async fn running(
    offline: &Arc<Offline>,
    server: &TestServer,
) -> tokio::task::JoinHandle<Result<(), Failure>> {
    let url = server.url("http");
    let started = offline.clone();
    let download = tokio::spawn(async move {
        started
            .fetch(|| Ok(url), Route::Direct, KEY.into(), PATH, |_, _| ())
            .await
    });
    for _ in 0..500 {
        if !server.requests().is_empty() {
            return download;
        }
        tokio::time::sleep(Duration::from_millis(10)).await;
    }
    panic!("the download did not ask");
}

#[tokio::test]
async fn a_download_can_be_cancelled() {
    let root = TempDir::new("offline");
    let offline = offline(&root);
    let server = TestServer::plain(|_| Answer::silence()).await;
    let download = running(&offline, &server).await;
    assert_eq!(offline.downloading(), [KEY]);
    let url = server.url("http");
    let second = offline
        .fetch(|| Ok(url), Route::Direct, KEY.into(), PATH, |_, _| ())
        .await;
    assert_eq!(second, Err(Failure::BUSY));
    offline.cancel(KEY);
    assert_eq!(download.await.unwrap(), Err(Failure::CANCELLED));
    assert!(offline.downloading().is_empty());
}

#[tokio::test]
async fn a_change_of_the_server_stops_downloads_and_clears_the_folders_first() {
    let root = TempDir::new("offline");
    let offline = offline(&root);
    let server = TestServer::plain(|_| Answer::silence()).await;
    let store = offline.store(&server.url("http"));
    store.create().unwrap();
    fs::write(store.folder().join(KEY.replace("original", "alac")), "x").unwrap();
    let download = running(&offline, &server).await;

    offline
        .change_server(|| {
            // Before the new server is stored.
            assert!(!store.folder().exists());
            Ok(())
        })
        .await
        .unwrap();
    assert_eq!(download.await.unwrap(), Err(Failure::CANCELLED));
    assert!(!store.folder().exists());
}

#[tokio::test]
async fn the_next_start_deletes_the_folders_of_other_servers() {
    let root = TempDir::new("offline");
    let offline = offline(&root);
    let (current, other) = (
        offline.store("https://current.example"),
        offline.store("https://other.example"),
    );
    for store in [&current, &other] {
        store.create().unwrap();
        fs::write(store.folder().join(KEY), "x").unwrap();
    }
    Offline::new(root.path().to_owned(), Some("https://current.example"));
    for _ in 0..500 {
        if !other.folder().exists() {
            break;
        }
        tokio::time::sleep(Duration::from_millis(10)).await;
    }
    assert!(!other.folder().exists());
    assert!(current.folder().join(KEY).exists());
}
