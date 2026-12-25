use super::*;
use crate::{
    net::Net,
    testing::{Answer, TempDir, TestServer},
};

const SERVER: &str = "http://192.0.2.7:8400";

#[test]
fn takes_paths_below_the_api() {
    for path in [
        "/api/v1/media/originals/1?sig=a%2Fb&exp=1",
        "/api/v1/playlists/1/export.m3u8",
        "/api/v1/library/x/../albums/1.zip",
        "/api/v1/media/Gr%C3%BC%C3%9Fe%20.zip",
    ] {
        let url = resolve(SERVER, path).unwrap_or_else(|| panic!("{path}"));
        assert!(url.as_str().starts_with("http://192.0.2.7:8400/api/v1/"));
    }
}

#[test]
fn refuses_other_places_and_encoded_forms() {
    for path in [
        "",
        "api/v1/x",
        "/",
        "/api/v2/x",
        "/api/v1",
        "/api/v1/../secret",
        "/api/v1/%2e%2e/secret",
        "/api/v1/%2E./../x",
        "/api/v1/a/../../../x",
        "/api/v1/..%2fsecret",
        "/api/v1/..%2Fsecret",
        "/api/v1/..%5csecret",
        "/api/v1/%252e%252e/secret",
        "/api/v1/..\\secret",
        "/api/v1/x%00",
        "//evil.test/api/v1/x",
        "/\\evil.test/api/v1/x",
        "http://evil.test/api/v1/x",
        "https://192.0.2.7:8400/api/v1/x",
        "/api/v1/x#part",
        "/api/v1/.\t./.\t./x",
    ] {
        assert_eq!(resolve(SERVER, path), None, "{path:?}");
    }
}

#[test]
fn reduces_a_suggestion_to_a_file_name() {
    for (suggested, name) in [
        ("Album.zip", "Album.zip"),
        ("../../etc/passwd", "passwd"),
        ("C:\\Windows\\x.dll", "x.dll"),
        ("a<b>c:d\"e|f?g*.zip", "abcdefg.zip"),
        ("  ..hidden. ", "hidden"),
        ("", "download"),
        ("../..", "download"),
        ("line\nbreak\u{0}.zip", "linebreak.zip"),
        ("evil\u{202e}piz.exe", "evilpiz.exe"),
        ("CON", "_CON"),
        ("lpt1.txt", "_lpt1.txt"),
        ("Grüße – Marsch.pdf", "Grüße – Marsch.pdf"),
    ] {
        assert_eq!(file_name(suggested), name, "{suggested:?}");
    }
    let long = file_name(&format!("{}.flac", "ä".repeat(300)));
    assert!(long.len() <= LONGEST_NAME && long.ends_with("ä.flac"));
}

#[test]
fn saves_bytes_and_replaces_an_existing_file() {
    let folder = TempDir::new("bytes");
    let target = folder.path().join("list.m3u8");
    fs::write(&target, "old").unwrap();
    save_bytes(&target, b"new").unwrap();
    assert_eq!(fs::read(&target).unwrap(), b"new");
    assert_eq!(folder.names(), ["list.m3u8"]);

    let missing = folder.path().join("missing").join("x");
    assert_eq!(save_bytes(&missing, b"x"), Err(Failure::WRITE_FAILED));
}

async fn download(
    answer: Answer,
    folder: &TempDir,
) -> (Result<(), Failure>, Vec<(u64, Option<u64>)>, TestServer) {
    let server = TestServer::plain(move |_| answer.clone()).await;
    let url = resolve(&server.url("http"), "/api/v1/album.zip?sig=1").unwrap();
    let client = Net::default().for_download().unwrap();
    let mut seen = Vec::new();
    let result = fetch(
        &client,
        url,
        &folder.path().join("album.zip"),
        |received, total| seen.push((received, total)),
    )
    .await;
    (result, seen, server)
}

#[tokio::test]
async fn saves_a_complete_file_with_progress_and_without_a_token() {
    let folder = TempDir::new("success");
    let (result, seen, server) = download(Answer::new(200, "content"), &folder).await;
    assert_eq!(result, Ok(()));
    assert_eq!(
        fs::read(folder.path().join("album.zip")).unwrap(),
        b"content"
    );
    assert_eq!(folder.names(), ["album.zip"]);
    assert_eq!(seen.first(), Some(&(0, Some(7))));
    assert_eq!(seen.last(), Some(&(7, Some(7))));
    let request = &server.requests()[0];
    assert_eq!(request.path, "/api/v1/album.zip?sig=1");
    assert_eq!(request.authorization, None);
}

#[tokio::test]
async fn a_broken_connection_leaves_no_file_and_keeps_an_existing_one() {
    for answer in [Answer::cut_off("half"), Answer::cut_off_chunked("half")] {
        let folder = TempDir::new("broken");
        fs::write(folder.path().join("album.zip"), "earlier").unwrap();
        let (result, _, _server) = download(answer, &folder).await;
        assert_eq!(result, Err(Failure::CONNECTION_LOST));
        assert_eq!(folder.names(), ["album.zip"]);
        assert_eq!(
            fs::read(folder.path().join("album.zip")).unwrap(),
            b"earlier"
        );
    }
}

#[tokio::test]
async fn redirects_and_error_statuses_save_nothing() {
    for (answer, failure) in [
        (
            Answer::new(302, "").header("Location", "/api/v1/other"),
            Failure::REDIRECTED,
        ),
        (Answer::new(404, "no"), Failure::HTTP_STATUS),
        (Answer::new(503, ""), Failure::HTTP_STATUS),
    ] {
        let folder = TempDir::new("status");
        let (result, _, server) = download(answer, &folder).await;
        assert_eq!(result, Err(failure));
        assert_eq!(folder.names(), Vec::<String>::new());
        assert_eq!(server.requests().len(), 1);
    }
}

#[test]
fn quitting_removes_the_temporary_files_being_written() {
    let folder = TempDir::new("download-quit");
    let target = folder.path().join("album.zip");
    let partials = Partials(Mutex::new(Vec::new()));
    let mut running = Partial::create(&partials, &target).unwrap();
    running.write(b"half").unwrap();
    let done = Partial::create(&partials, &folder.path().join("done.zip")).unwrap();
    done.finish(&folder.path().join("done.zip")).unwrap();

    partials.remove();

    let left: Vec<_> = std::fs::read_dir(folder.path())
        .unwrap()
        .map(|entry| entry.unwrap().file_name())
        .collect();
    assert_eq!(left, ["done.zip"]);
    // The download cannot put a half file under the chosen name any more.
    assert!(running.finish(&target).is_err());
}
