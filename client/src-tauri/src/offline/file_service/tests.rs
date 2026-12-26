use std::{fs, net::IpAddr};

use tokio::{
    io::{AsyncReadExt, AsyncWriteExt},
    net::TcpStream,
};

use super::*;
use crate::testing::TempDir;

const KEY: &str = "0b9c1c52-6a3e-4f0e-9d0b-2f5f3c1e7a10-original";
const IMAGE: &str = "5f0e2d8a-1c4b-4a77-9b51-6f2a0c3d9e41";
const CONTENT: &[u8] = b"fLaC0123456789abcdefghij";

struct Answer {
    status: u16,
    headers: Vec<(String, String)>,
    body: Vec<u8>,
}

impl Answer {
    fn header(&self, name: &str) -> Option<&str> {
        self.headers
            .iter()
            .find(|(key, _)| key == name)
            .map(|(_, value)| value.as_str())
    }

    /// Every header but the date and the echo of the request's `Connection: close`.
    fn names(&self) -> Vec<&str> {
        let mut names: Vec<_> = self
            .headers
            .iter()
            .map(|(key, _)| key.as_str())
            .filter(|key| !matches!(*key, "date" | "connection"))
            .collect();
        names.sort_unstable();
        names
    }
}

struct Served {
    service: FileService,
    folder: TempDir,
}

impl Served {
    async fn new() -> Self {
        let folder = TempDir::new("files");
        fs::write(folder.path().join(KEY), CONTENT).unwrap();
        fs::write(folder.path().join(IMAGE), b"\x89PNG\r\n\x1a\n").unwrap();
        let service = FileService::start(folder.path().to_owned()).await.unwrap();
        Self { service, folder }
    }

    fn secret(&self) -> String {
        self.service.secret.clone()
    }

    fn host(&self) -> String {
        self.service.address().to_string()
    }

    fn path(&self, name: &str) -> String {
        format!("/{}/{name}", self.secret())
    }

    /// The bytes of one request, written as they are.
    async fn send(&self, head: String) -> Answer {
        let mut stream = TcpStream::connect(self.service.address()).await.unwrap();
        stream.write_all(head.as_bytes()).await.unwrap();
        let mut bytes = Vec::new();
        stream.read_to_end(&mut bytes).await.unwrap();
        let end = bytes
            .windows(4)
            .position(|window| window == b"\r\n\r\n")
            .expect("an answer");
        let head = String::from_utf8(bytes[..end].to_vec()).unwrap();
        let mut lines = head.split("\r\n");
        let status = lines.next().unwrap()[9..12].parse().unwrap();
        let headers = lines
            .map(|line| {
                let (name, value) = line.split_once(':').unwrap();
                (name.to_ascii_lowercase(), value.trim().to_owned())
            })
            .collect();
        Answer {
            status,
            headers,
            body: bytes[end + 4..].to_vec(),
        }
    }

    async fn request(&self, method: &str, path: &str, extra: &str) -> Answer {
        self.send(format!(
            "{method} {path} HTTP/1.1\r\nHost: {}\r\nConnection: close\r\n{extra}\r\n",
            self.host()
        ))
        .await
    }

    async fn get(&self, path: &str) -> Answer {
        self.request("GET", path, "").await
    }

    async fn range(&self, range: &str) -> Answer {
        self.request("GET", &self.path(KEY), &format!("Range: {range}\r\n"))
            .await
    }
}

fn assert_refused(answer: &Answer, what: &str) {
    assert_eq!(answer.status, 404, "{what}");
    assert!(answer.body.is_empty(), "{what}");
    assert_eq!(answer.header("content-length"), Some("0"), "{what}");
    // The same answer for every reason: nothing tells them apart.
    assert_eq!(answer.names(), ["content-length"], "{what}");
}

#[tokio::test]
async fn a_file_is_served_whole_with_its_type_and_no_cors_header() {
    let served = Served::new().await;
    let answer = served.get(&served.path(KEY)).await;
    assert_eq!(answer.status, 200);
    assert_eq!(answer.body, CONTENT);
    assert_eq!(answer.header("content-type"), Some("audio/flac"));
    assert_eq!(answer.header("content-length"), Some("24"));
    assert_eq!(answer.header("accept-ranges"), Some("bytes"));
    assert_eq!(answer.header("cache-control"), Some("no-store"));
    assert!(!answer
        .names()
        .iter()
        .any(|name| name.starts_with("access-control")));
    let cover = served.get(&served.path(IMAGE)).await;
    assert_eq!(cover.header("content-type"), Some("image/png"));
}

#[tokio::test]
async fn ranges_return_the_asked_bytes() {
    let served = Served::new().await;
    for (range, bytes, content_range) in [
        ("bytes=0-3", &CONTENT[..4], "bytes 0-3/24"),
        ("bytes=4-13", &CONTENT[4..14], "bytes 4-13/24"),
        ("bytes=20-", &CONTENT[20..], "bytes 20-23/24"),
        ("bytes=-4", &CONTENT[20..], "bytes 20-23/24"),
        ("bytes=20-999", &CONTENT[20..], "bytes 20-23/24"),
        ("bytes=-999", CONTENT, "bytes 0-23/24"),
    ] {
        let answer = served.range(range).await;
        assert_eq!(answer.status, 206, "{range}");
        assert_eq!(answer.body, bytes, "{range}");
        assert_eq!(
            answer.header("content-range"),
            Some(content_range),
            "{range}"
        );
        assert_eq!(
            answer.header("content-length"),
            Some(bytes.len().to_string().as_str()),
            "{range}"
        );
    }
}

#[tokio::test]
async fn a_range_behind_the_end_is_not_satisfiable() {
    let served = Served::new().await;
    for range in ["bytes=24-", "bytes=99-100", "bytes=-0"] {
        let answer = served.range(range).await;
        assert_eq!(answer.status, 416, "{range}");
        assert_eq!(
            answer.header("content-range"),
            Some("bytes */24"),
            "{range}"
        );
        assert!(answer.body.is_empty(), "{range}");
    }
}

#[tokio::test]
async fn a_range_that_cannot_be_read_gets_the_whole_file() {
    let served = Served::new().await;
    for range in ["bytes=0-1,4-5", "items=0-1", "bytes=5-2", "bytes=a-b"] {
        let answer = served.range(range).await;
        assert_eq!(answer.status, 200, "{range}");
        assert_eq!(answer.body, CONTENT, "{range}");
    }
}

#[tokio::test]
async fn head_gets_the_headers_without_the_bytes() {
    let served = Served::new().await;
    let answer = served
        .request("HEAD", &served.path(KEY), "Range: bytes=0-3\r\n")
        .await;
    assert_eq!(answer.status, 200);
    assert_eq!(answer.header("content-length"), Some("24"));
    assert!(answer.body.is_empty());
}

#[tokio::test]
async fn a_large_file_arrives_in_one_piece() {
    let served = Served::new().await;
    let content: Vec<u8> = (0..CHUNK * 5 + 17).map(|at| (at % 251) as u8).collect();
    fs::write(served.folder.path().join(KEY), &content).unwrap();
    assert_eq!(served.get(&served.path(KEY)).await.body, content);
    let part = served.range("bytes=70000-200000").await;
    assert_eq!(part.body, &content[70000..=200_000]);
}

#[tokio::test]
async fn a_wrong_secret_gets_nothing() {
    let served = Served::new().await;
    let secret = served.secret();
    let mut other = secret.clone().into_bytes();
    other[63] = if other[63] == b'0' { b'1' } else { b'0' };
    let other = String::from_utf8(other).unwrap();
    for path in [
        format!("/{other}/{KEY}"),
        format!("/{}/{KEY}", &secret[..63]),
        format!("/{secret}0/{KEY}"),
        format!("//{KEY}"),
        format!("/{KEY}"),
        format!("/{secret}"),
        format!("/{secret}/"),
        "/".to_owned(),
    ] {
        assert_refused(&served.get(&path).await, &path);
    }
}

#[tokio::test]
async fn each_start_has_a_secret_and_of_256_bits() {
    let first = Served::new().await;
    let second = Served::new().await;
    assert_eq!(first.secret().len(), 64);
    assert!(first.secret().bytes().all(|byte| byte.is_ascii_hexdigit()));
    assert_ne!(first.secret(), second.secret());
    let path = format!("/{}/{KEY}", first.secret());
    assert_refused(&second.get(&path).await, "the secret of another start");
}

#[tokio::test]
async fn another_host_is_refused() {
    let served = Served::new().await;
    let port = served.service.address().port();
    let path = served.path(KEY);
    for hosts in [
        format!("Host: localhost:{port}\r\n"),
        "Host: 127.0.0.1\r\n".to_owned(),
        format!("Host: 127.0.0.1:{}\r\n", port.wrapping_add(1)),
        format!("Host: rebound.example:{port}\r\n"),
        format!("Host: {0}\r\nHost: {0}\r\n", served.host()),
        String::new(),
    ] {
        let answer = served
            .send(format!(
                "GET {path} HTTP/1.1\r\n{hosts}Connection: close\r\n\r\n"
            ))
            .await;
        assert_refused(&answer, &hosts);
    }
}

#[tokio::test]
async fn other_methods_get_nothing() {
    let served = Served::new().await;
    for method in ["POST", "PUT", "DELETE", "PATCH", "OPTIONS", "TRACE"] {
        let answer = served.request(method, &served.path(KEY), "").await;
        assert_refused(&answer, method);
    }
    assert_eq!(
        fs::read(served.folder.path().join(KEY)).unwrap(),
        CONTENT,
        "nothing was changed"
    );
}

#[tokio::test]
async fn names_outside_the_pattern_get_nothing() {
    let served = Served::new().await;
    let id = IMAGE;
    // Each of these files exists where its name leads to, so only the name can refuse it.
    let present = [
        "server.json".to_owned(),
        format!("{KEY}.part"),
        format!("{KEY}.part.json"),
        format!("{id}-flac"),
        format!("{id}-aac-"),
        format!("{id}-aac-12345"),
        id.to_uppercase(),
    ];
    for name in &present {
        fs::write(served.folder.path().join(name), "not for you").unwrap();
    }
    let inside = served.folder.path().join(id.to_owned() + "-alac");
    fs::create_dir(&inside).unwrap();
    for name in present.iter().map(String::as_str).chain([
        "..",
        "%2e%2e%2fserver.json",
        "../server.json",
        &format!("../{KEY}"),
        &format!("{KEY}/"),
        &format!("{KEY}/.."),
        &format!("{KEY}?x=1"),
        // A folder, and a file that is not there.
        &format!("{id}-alac"),
        &format!("{id}-aac-128"),
    ]) {
        assert_refused(&served.get(&served.path(name)).await, name);
    }
}

#[cfg(unix)]
#[tokio::test]
async fn a_link_is_not_followed() {
    let served = Served::new().await;
    let outside = TempDir::new("outside");
    fs::write(outside.path().join("secret"), "private").unwrap();
    let name = format!("{IMAGE}-alac");
    std::os::unix::fs::symlink(
        outside.path().join("secret"),
        served.folder.path().join(&name),
    )
    .unwrap();
    assert_refused(&served.get(&served.path(&name)).await, "a link");
}

#[test]
fn file_keys_and_image_ids_are_names() {
    for variant in ["", "-original", "-alac", "-aac-128", "-aac-320"] {
        assert!(is_file_name(&format!("{IMAGE}{variant}")), "{variant}");
    }
    assert!(!is_file_name("original"));
    assert!(!is_file_name(""));
    assert!(!is_file_name(&"é".repeat(36)));
}

/// An address of this computer that is not loopback, if it has one. No packet is sent.
fn lan_address() -> Option<IpAddr> {
    let probe = std::net::UdpSocket::bind("0.0.0.0:0").ok()?;
    probe.connect("192.0.2.1:9").ok()?;
    let address = probe.local_addr().ok()?.ip();
    (!address.is_loopback()).then_some(address)
}

#[tokio::test]
async fn it_is_bound_to_the_loopback_address_only() {
    let served = Served::new().await;
    let address = served.service.address();
    assert_eq!(address.ip(), IpAddr::V4(Ipv4Addr::LOCALHOST));
    assert_ne!(address.port(), 0);
    assert!(TcpStream::connect(("::1", address.port())).await.is_err());
    // Without a network there is no other address to try.
    if let Some(other) = lan_address() {
        assert!(TcpStream::connect((other, address.port())).await.is_err());
    }
}

#[tokio::test]
async fn it_stops_when_dropped() {
    let served = Served::new().await;
    let address = served.service.address();
    drop(served);
    tokio::time::sleep(Duration::from_millis(100)).await;
    assert!(TcpStream::connect(address).await.is_err());
}

#[test]
fn the_first_bytes_name_the_type() {
    for (head, kind) in [
        (&b"fLaC\0\0\0\x22"[..], "audio/flac"),
        (b"ID3\x04\0", "audio/mpeg"),
        (b"\xff\xfb\x90\x64", "audio/mpeg"),
        (b"\xff\xf1\x50\x80", "audio/aac"),
        (b"\0\0\0\x20ftypM4A ", "audio/mp4"),
        (b"OggS\0", "audio/ogg"),
        (b"RIFF\0\0\0\0WAVE", "audio/wav"),
        (b"RIFF\0\0\0\0WEBP", "image/webp"),
        (b"FORM\0\0\0\0AIFF", "audio/aiff"),
        (b"\x89PNG\r\n", "image/png"),
        (b"\xff\xd8\xff\xe0", "image/jpeg"),
        (b"", "application/octet-stream"),
        (b"<html>", "application/octet-stream"),
    ] {
        assert_eq!(content_type(head), kind, "{head:?}");
    }
}
