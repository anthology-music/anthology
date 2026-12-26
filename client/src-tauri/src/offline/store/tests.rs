use std::{
    fs,
    sync::atomic::{AtomicU64, Ordering},
};

use super::*;
use crate::{
    net::{Net, Route},
    testing::{Answer, Request, TempDir, TestServer},
};

const KEY: &str = "0b9c1c52-6a3e-4f0e-9d0b-2f5f3c1e7a10-original";
const OTHER: &str = "0b9c1c52-6a3e-4f0e-9d0b-2f5f3c1e7a10-aac-256";
const IMAGE: &str = "5f0e2d8a-1c4b-4a77-9b51-6f2a0c3d9e41";
const TRACK: &str = "7a1d3f66-2f55-4d0a-8b0e-0c6c6a1f2b33";
const ALICE: &str = "11111111-1111-4111-8111-111111111111";
const BOB: &str = "22222222-2222-4222-8222-222222222222";
const TAG: &str = "\"v1\"";

fn store() -> (TempDir, Store) {
    let folder = TempDir::new("store");
    let store = Store::new(folder.path().join("server"));
    (folder, store)
}

/// Space without a minimum.
fn room() -> Space {
    Space {
        minimum: 0,
        ..Space::default()
    }
}

fn names(store: &Store) -> Vec<String> {
    store
        .entries()
        .unwrap()
        .into_iter()
        .map(|entry| entry.name)
        .collect()
}

async fn fetch(store: &Store, server: &TestServer, space: &Space) -> Result<(), Failure> {
    let url = Url::parse(&format!("{}/api/v1/media/x?sig=1", server.url("http"))).unwrap();
    let client = Net::default().for_download().unwrap();
    store.download(&client, url, KEY, space, |_, _| ()).await
}

/// A part of `0123` with the tag `"v1"`, as a download that broke off leaves it.
fn started(store: &Store, bytes: &str) {
    store.create().unwrap();
    fs::write(store.path(KEY, PART), bytes).unwrap();
    store
        .replace(&store.path(KEY, ETAG), &Tag { etag: TAG.into() })
        .unwrap();
}

fn content(store: &Store) -> String {
    fs::read_to_string(store.path(KEY, "")).unwrap()
}

#[tokio::test]
async fn a_file_appears_under_its_name_when_complete() {
    let (_folder, store) = store();
    let server = TestServer::plain(|_| Answer::new(200, "0123456789").header("ETag", TAG)).await;
    let mut progress = Vec::new();
    let url = Url::parse(&format!("{}/api/v1/media/x", server.url("http"))).unwrap();
    let client = Net::default().for_download().unwrap();
    store
        .download(&client, url, KEY, &room(), |received, total| {
            progress.push((received, total));
        })
        .await
        .unwrap();
    assert_eq!(content(&store), "0123456789");
    assert_eq!(names(&store), [KEY]);
    assert_eq!(progress.first(), Some(&(0, 10)));
    assert_eq!(progress.last(), Some(&(10, 10)));
    // What is there already is not asked for again.
    fetch(&store, &server, &room()).await.unwrap();
    assert_eq!(server.requests().len(), 1);
}

#[tokio::test]
async fn a_broken_connection_keeps_the_part_and_the_next_try_goes_on() {
    let (_folder, store) = store();
    let broken = TestServer::plain(|_| Answer::cut_off("0123").header("ETag", TAG)).await;
    assert_eq!(
        fetch(&store, &broken, &room()).await,
        Err(Failure::CONNECTION_LOST)
    );
    assert_eq!(fs::read_to_string(store.path(KEY, PART)).unwrap(), "0123");
    assert!(!store.path(KEY, "").exists());
    assert_eq!(store.files().unwrap().partial[0].size, 4);

    let server = TestServer::plain(|request: &Request| {
        assert_eq!(request.range.as_deref(), Some("bytes=4-"));
        assert_eq!(request.if_range.as_deref(), Some(TAG));
        Answer::new(206, "456789").header("Content-Range", "bytes 4-9/10")
    })
    .await;
    fetch(&store, &server, &room()).await.unwrap();
    assert_eq!(content(&store), "0123456789");
    assert_eq!(names(&store), [KEY]);
}

#[tokio::test]
async fn a_range_that_does_not_start_where_the_part_ends_discards_it() {
    for range in ["bytes 3-9/10", "bytes 4-8/10", "items 4-9/10"] {
        let (_folder, store) = store();
        started(&store, "0123");
        let server =
            TestServer::plain(move |_| Answer::new(206, "456789").header("Content-Range", range))
                .await;
        assert_eq!(
            fetch(&store, &server, &room()).await,
            Err(Failure::CHANGED),
            "{range}"
        );
        assert!(names(&store).is_empty(), "{range}");
    }
}

#[tokio::test]
async fn a_changed_file_starts_again_without_a_mixture() {
    let (_folder, store) = store();
    started(&store, "0123");
    let server = TestServer::plain(|_| Answer::new(200, "abcdef").header("ETag", "\"v2\"")).await;
    fetch(&store, &server, &room()).await.unwrap();
    assert_eq!(content(&store), "abcdef");
    assert_eq!(names(&store), [KEY]);
}

#[tokio::test]
async fn a_part_without_a_tag_is_not_resumed() {
    let (_folder, store) = store();
    store.create().unwrap();
    fs::write(store.path(KEY, PART), "old!").unwrap();
    let server = TestServer::plain(|request: &Request| {
        assert_eq!(request.range, None);
        Answer::new(200, "abc")
    })
    .await;
    fetch(&store, &server, &room()).await.unwrap();
    assert_eq!(content(&store), "abc");
}

#[tokio::test]
async fn a_weak_tag_is_not_kept() {
    let (_folder, store) = store();
    let server = TestServer::plain(|_| Answer::cut_off("01").header("ETag", "W/\"v1\"")).await;
    assert!(fetch(&store, &server, &room()).await.is_err());
    assert_eq!(names(&store), [format!("{KEY}{PART}")]);
}

#[tokio::test]
async fn a_part_that_was_whole_is_finished() {
    let (_folder, store) = store();
    started(&store, "0123");
    let server =
        TestServer::plain(|_| Answer::new(416, "").header("Content-Range", "bytes */4")).await;
    fetch(&store, &server, &room()).await.unwrap();
    assert_eq!(content(&store), "0123");
    assert_eq!(names(&store), [KEY]);
}

#[tokio::test]
async fn a_part_of_another_size_than_the_file_is_discarded() {
    let (_folder, store) = store();
    started(&store, "0123");
    let server =
        TestServer::plain(|_| Answer::new(416, "").header("Content-Range", "bytes */2")).await;
    assert_eq!(fetch(&store, &server, &room()).await, Err(Failure::CHANGED));
    assert!(names(&store).is_empty());
}

#[tokio::test]
async fn an_answer_without_a_length_is_refused_and_the_part_stays() {
    let (_folder, store) = store();
    let server = TestServer::plain(|_| Answer::cut_off_chunked("0123")).await;
    assert_eq!(
        fetch(&store, &server, &room()).await,
        Err(Failure::NOT_READY)
    );
    assert!(names(&store).is_empty());
    started(&store, "0123");
    assert_eq!(
        fetch(&store, &server, &room()).await,
        Err(Failure::NOT_READY)
    );
    assert_eq!(fs::read_to_string(store.path(KEY, PART)).unwrap(), "0123");
}

#[tokio::test]
async fn redirects_and_errors_store_nothing() {
    for (status, failure) in [
        (302, Failure::REDIRECTED),
        (403, Failure::HTTP_STATUS),
        (500, Failure::HTTP_STATUS),
        (206, Failure::HTTP_STATUS),
    ] {
        let (_folder, store) = store();
        let server = TestServer::plain(move |_| {
            Answer::new(status, "no").header("Location", "/api/v1/elsewhere")
        })
        .await;
        assert_eq!(fetch(&store, &server, &room()).await, Err(failure));
        assert!(names(&store).is_empty());
        assert_eq!(server.requests().len(), 1);
    }
}

#[tokio::test]
async fn a_full_disk_stops_before_a_byte_is_stored() {
    let (_folder, store) = store();
    let server = TestServer::plain(|_| Answer::new(200, "0123456789")).await;
    let full = Space {
        minimum: u64::MAX,
        ..Space::default()
    };
    assert_eq!(fetch(&store, &server, &full).await, Err(Failure::DISK_FULL));
    assert!(server.requests().is_empty());
    // Room for the minimum, but not for the file.
    let tight = Space {
        minimum: 100,
        free: Arc::new(|_| Ok(109)),
    };
    assert_eq!(
        fetch(&store, &server, &tight).await,
        Err(Failure::DISK_FULL)
    );
    assert!(names(&store).is_empty());
}

#[tokio::test]
async fn a_disk_that_fills_up_stops_the_download_and_keeps_the_part() {
    let (_folder, store) = store();
    let body = "x".repeat(2 * LOOK_EVERY as usize);
    let server = TestServer::plain(move |_| Answer::new(200, &body).header("ETag", TAG)).await;
    let looks = Arc::new(AtomicU64::new(0));
    let counted = looks.clone();
    let filling = Space {
        minimum: 1,
        // Enough when asked before the download and for its length, then nothing.
        free: Arc::new(move |_| {
            Ok(if counted.fetch_add(1, Ordering::Relaxed) < 2 {
                u64::MAX
            } else {
                0
            })
        }),
    };
    assert_eq!(
        fetch(&store, &server, &filling).await,
        Err(Failure::DISK_FULL)
    );
    assert!(!store.path(KEY, "").exists());
    let part = fs::metadata(store.path(KEY, PART)).unwrap().len();
    assert!(part < 2 * LOOK_EVERY);
}

#[tokio::test]
async fn the_download_goes_through_the_proxy_it_is_given() {
    let (_folder, store) = store();
    let proxy = TestServer::plain(|_| Answer::new(200, "abc")).await;
    let client = Net::default()
        .for_download_over(Route::Proxy(proxy.url("http")))
        .unwrap();
    let url = Url::parse("http://music.invalid/api/v1/media/x").unwrap();
    store
        .download(&client, url, KEY, &room(), |_, _| ())
        .await
        .unwrap();
    assert_eq!(content(&store), "abc");
    assert_eq!(
        proxy.requests()[0].path,
        "http://music.invalid/api/v1/media/x"
    );
}

#[tokio::test]
async fn a_name_that_is_no_key_is_refused() {
    let (_folder, store) = store();
    let server = TestServer::plain(|_| Answer::new(200, "x")).await;
    let url = Url::parse(&server.url("http")).unwrap();
    let client = Net::default().for_download().unwrap();
    for name in ["../escape", "server.json", "", &format!("{KEY}.part")] {
        let found = store
            .download(&client, url.clone(), name, &room(), |_, _| ())
            .await;
        assert_eq!(found, Err(Failure::REFUSED_PATH), "{name}");
    }
    assert!(server.requests().is_empty());
}

fn list(stored: Option<&str>, wanted: Option<&str>, covers: &[&str]) -> List {
    let keys = Keys {
        stored: stored.map(str::to_owned),
        wanted: wanted.map(str::to_owned),
    };
    List {
        tracks: [(TRACK.to_owned(), keys)].into(),
        covers: covers.iter().map(ToString::to_string).collect(),
    }
}

fn put(store: &Store, name: &str) {
    store.create().unwrap();
    fs::write(store.folder().join(name), "x").unwrap();
}

#[test]
fn a_file_is_removed_only_if_no_account_needs_it() {
    let (_folder, store) = store();
    for name in [KEY, OTHER, IMAGE, &format!("{OTHER}{PART}")] {
        put(&store, name);
    }
    store
        .set_list(ALICE, &list(Some(KEY), Some(OTHER), &[IMAGE]))
        .unwrap();
    store.set_list(BOB, &list(Some(KEY), None, &[])).unwrap();
    store.remove_unused(&[]).unwrap();
    assert_eq!(store.files().unwrap().complete.len(), 3);
    assert_eq!(store.files().unwrap().partial.len(), 1);

    // Alice removes everything; what Bob has stays.
    store.set_list(ALICE, &List::default()).unwrap();
    store.remove_unused(&[]).unwrap();
    assert_eq!(
        store.files().unwrap().complete,
        [Entry {
            name: KEY.into(),
            size: 1
        }]
    );
    assert!(store.files().unwrap().partial.is_empty());
    assert_eq!(
        store.list_of(BOB).unwrap(),
        Some(list(Some(KEY), None, &[]))
    );
}

#[test]
fn what_is_played_stays() {
    let (_folder, store) = store();
    put(&store, KEY);
    store.remove_unused(&[KEY.to_owned()]).unwrap();
    assert_eq!(names(&store), [KEY]);
    store.remove_unused(&[]).unwrap();
    assert!(names(&store).is_empty());
}

#[test]
fn a_list_that_cannot_be_read_stops_the_removal() {
    let (_folder, store) = store();
    put(&store, KEY);
    put(&store, &format!("{BOB}{LIST}"));
    assert_eq!(store.remove_unused(&[]), Err(Failure::UNAVAILABLE));
    assert!(store.path(KEY, "").exists());
}

#[test]
fn removing_the_lists_of_others_keeps_their_outboxes() {
    let (_folder, store) = store();
    let outbox = serde_json::json!([{"play": 1}]);
    store.set_list(ALICE, &list(Some(KEY), None, &[])).unwrap();
    store.set_list(BOB, &list(Some(OTHER), None, &[])).unwrap();
    store.set_outbox(BOB, Some(&outbox)).unwrap();
    store.remove_other_lists(ALICE).unwrap();
    assert!(store.list_of(ALICE).unwrap().is_some());
    assert_eq!(store.list_of(BOB).unwrap(), None);
    assert_eq!(store.outbox_of(BOB).unwrap(), Some(outbox));
    // The outbox goes when it is set to nothing, and no file of another kind is listed.
    store.set_outbox(BOB, None).unwrap();
    store.set_outbox(BOB, None).unwrap();
    assert_eq!(store.outbox_of(BOB).unwrap(), None);
    assert_eq!(store.files().unwrap(), Files::default());
}

#[test]
fn accounts_and_keys_that_are_no_names_are_refused() {
    let (_folder, store) = store();
    assert_eq!(
        store.set_list("../x", &List::default()),
        Err(Failure::REFUSED_PATH)
    );
    assert_eq!(store.outbox_of("x"), Err(Failure::REFUSED_PATH));
    assert_eq!(
        store.set_list(ALICE, &list(Some("../x"), None, &[])),
        Err(Failure::REFUSED_PATH)
    );
    assert_eq!(
        store.set_list(ALICE, &list(None, None, &["server.json"])),
        Err(Failure::REFUSED_PATH)
    );
}

#[test]
fn a_change_of_the_server_deletes_the_folders_of_others() {
    let root = TempDir::new("servers");
    let current = root.path().join(folder_name("https://current.example"));
    let other = root.path().join(folder_name("https://other.example"));
    assert_ne!(current, other);
    for folder in [&current, &other] {
        fs::create_dir_all(folder.join("inner")).unwrap();
        fs::write(folder.join("inner/file"), "x").unwrap();
    }
    clear_others(root.path(), "https://current.example");
    assert!(current.exists());
    assert!(!other.exists());
    clear(root.path());
    assert!(!root.path().exists());
}
