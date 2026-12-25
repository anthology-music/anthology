//! Every row of the table in the design of the change `desktop-app` ("Server address").

use std::time::Duration;

use super::*;
use crate::testing::{Answer, Certificates, Request, TestServer, Tls};

const APP: &str = "tauri://localhost";
const BODY: &str = r#"{"status": "ok", "version": "0.2.0"}"#;

fn anthology() -> Answer {
    Answer::new(200, BODY).header("Access-Control-Allow-Origin", APP)
}

fn redirect(to: String) -> Answer {
    Answer::new(307, "").header("Location", &to)
}

fn net(certificates: Option<&Certificates>) -> Net {
    Net {
        // Long enough for a handshake on a busy runner; the silent server waits it out.
        connect_timeout: Duration::from_secs(4),
        check_timeout: Duration::from_secs(4),
        extra_roots: certificates
            .map(|c| c.authority.clone())
            .into_iter()
            .collect(),
        ..Net::default()
    }
}

fn expected(outcome: Outcome, url: String, version: Option<&str>) -> Checked {
    Checked {
        outcome,
        encrypted: url.starts_with("https"),
        url: Some(url),
        version: version.map(Into::into),
    }
}

async fn https(
    certificates: &Certificates,
    handler: impl Fn(&Request) -> Answer + Send + Sync + 'static,
) -> TestServer {
    TestServer::start(Tls::With(certificates), handler).await
}

#[tokio::test]
async fn a_trusted_https_server_is_used() {
    let certificates = Certificates::new();
    let server = https(&certificates, |_| anthology()).await;
    let checked = check(&server.address(), APP, &net(Some(&certificates))).await;
    assert_eq!(
        checked,
        expected(Outcome::Ok, server.url("https"), Some("0.2.0"))
    );
    let requests = server.requests();
    assert_eq!(requests.len(), 1);
    assert_eq!(requests[0].path, "/api/v1/health");
    assert_eq!(requests[0].origin.as_deref(), Some(APP));
    assert_eq!(server.plain_requests(), 0);
}

#[tokio::test]
async fn an_untrusted_certificate_ends_the_attempt_without_http() {
    let certificates = Certificates::new();
    let server = https(&certificates, |_| anthology()).await;
    for address in [server.address(), server.url("https")] {
        let checked = check(&address, APP, &net(None)).await;
        assert_eq!(
            checked,
            expected(Outcome::Certificate, server.url("https"), None)
        );
    }
    assert_eq!(server.requests().len(), 0);
}

#[tokio::test]
async fn a_missing_certificate_ends_the_attempt_without_http() {
    let server = TestServer::start(Tls::NoCertificate, |_| anthology()).await;
    let checked = check(&server.address(), APP, &net(None)).await;
    assert_eq!(
        checked,
        expected(Outcome::Certificate, server.url("https"), None)
    );
    assert_eq!(server.requests().len(), 0);
}

#[tokio::test]
async fn another_web_server_over_https_is_not_anthology_and_http_is_not_tried() {
    let certificates = Certificates::new();
    for answer in [
        Answer::new(200, "<html>Welcome</html>"),
        Answer::new(200, r#"{"status": "ok"}"#),
        Answer::new(404, ""),
        Answer::new(500, ""),
        Answer::new(200, &"x".repeat(100_000)),
        Answer::raw("SSH-2.0-OpenSSH\r\n"),
    ] {
        let server = https(&certificates, move |_| answer.clone()).await;
        let checked = check(&server.address(), APP, &net(Some(&certificates))).await;
        assert_eq!(
            checked,
            expected(Outcome::NotAnthology, server.url("https"), None)
        );
        assert_eq!(server.plain_requests(), 0);
    }
}

#[tokio::test]
async fn a_port_without_tls_is_tried_over_http() {
    let server = TestServer::plain(|_| anthology()).await;
    let checked = check(&server.address(), APP, &net(None)).await;
    assert_eq!(
        checked,
        expected(Outcome::Ok, server.url("http"), Some("0.2.0"))
    );
}

#[tokio::test]
async fn no_answer_over_https_is_tried_over_http() {
    let certificates = Certificates::new();
    for first in [Answer::hangup(), Answer::silence()] {
        let server = https(&certificates, move |request| {
            if request.tls {
                first.clone()
            } else {
                anthology()
            }
        })
        .await;
        let checked = check(&server.address(), APP, &net(Some(&certificates))).await;
        assert_eq!(
            checked,
            expected(Outcome::Ok, server.url("http"), Some("0.2.0"))
        );
    }
}

#[tokio::test]
async fn a_refused_connection_is_unreachable() {
    let port = {
        let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
        listener.local_addr().unwrap().port()
    };
    let checked = check(&format!("127.0.0.1:{port}"), APP, &net(None)).await;
    // Both ways were tried; the last one is named.
    assert_eq!(
        checked,
        expected(
            Outcome::Unreachable,
            format!("http://127.0.0.1:{port}"),
            None
        )
    );
}

#[tokio::test]
async fn an_https_address_never_falls_back() {
    let server = TestServer::plain(|_| anthology()).await;
    let checked = check(&server.url("https"), APP, &net(None)).await;
    assert_eq!(
        checked,
        expected(Outcome::Unreachable, server.url("https"), None)
    );
    assert_eq!(server.requests().len(), 0);
}

#[tokio::test]
async fn anthology_without_the_cors_header_is_too_old() {
    let certificates = Certificates::new();
    for allowed in [None, Some("https://elsewhere.test")] {
        let answer = move |_: &Request| match allowed {
            Some(origin) => Answer::new(200, BODY).header("Access-Control-Allow-Origin", origin),
            None => Answer::new(200, BODY),
        };
        let server = https(&certificates, answer).await;
        let checked = check(&server.address(), APP, &net(Some(&certificates))).await;
        assert_eq!(
            checked,
            expected(Outcome::TooOld, server.url("https"), Some("0.2.0"))
        );
        let server = TestServer::plain(answer).await;
        let checked = check(&server.url("http"), APP, &net(None)).await;
        assert_eq!(
            checked,
            expected(Outcome::TooOld, server.url("http"), Some("0.2.0"))
        );
    }
}

#[tokio::test]
async fn gateway_errors_are_unreachable_and_http_is_not_tried() {
    let certificates = Certificates::new();
    for status in [502, 503, 504] {
        let server = https(&certificates, move |_| Answer::new(status, "")).await;
        let checked = check(&server.address(), APP, &net(Some(&certificates))).await;
        assert_eq!(
            checked,
            expected(Outcome::Unreachable, server.url("https"), None)
        );
        assert_eq!(server.plain_requests(), 0);
    }
}

#[tokio::test]
async fn a_redirect_is_followed_once_and_the_final_origin_used() {
    let certificates = Certificates::new();
    let target = https(&certificates, |_| anthology()).await;
    let to = format!("{}/api/v1/health", target.url("https"));
    let server = TestServer::plain(move |_| redirect(to.clone())).await;
    let checked = check(&server.url("http"), APP, &net(Some(&certificates))).await;
    assert_eq!(
        checked,
        expected(Outcome::Ok, target.url("https"), Some("0.2.0"))
    );
}

#[tokio::test]
async fn a_redirect_is_checked_like_an_entered_address() {
    // A second redirect.
    let loops = TestServer::plain(|_| redirect("/api/v1/health".into())).await;
    let checked = check(&loops.url("http"), APP, &net(None)).await;
    assert_eq!(
        checked,
        expected(Outcome::NotAnthology, loops.url("http"), None)
    );
    assert_eq!(loops.requests().len(), 2);

    // To a path, a query or other credentials.
    for to in [
        "/anthology/api/v1/health",
        "/login?next=x",
        "http://u:p@127.0.0.1:1/api/v1/health",
        "ftp://127.0.0.1/api/v1/health",
    ] {
        let server = TestServer::plain(move |_| redirect(to.into())).await;
        let checked = check(&server.url("http"), APP, &net(None)).await;
        assert_eq!(
            checked,
            expected(Outcome::NotAnthology, server.url("http"), None),
            "{to}"
        );
        assert_eq!(server.requests().len(), 1);
    }
}

#[tokio::test]
async fn a_redirect_from_https_to_http_is_refused() {
    let certificates = Certificates::new();
    let target = TestServer::plain(|_| anthology()).await;
    let to = format!("{}/api/v1/health", target.url("http"));
    let server = https(&certificates, move |_| redirect(to.clone())).await;
    let checked = check(&server.address(), APP, &net(Some(&certificates))).await;
    assert_eq!(
        checked,
        expected(Outcome::InsecureRedirect, server.url("https"), None)
    );
    assert_eq!(target.requests().len(), 0);
    assert_eq!(server.plain_requests(), 0);
}

#[tokio::test]
async fn a_redirect_to_an_untrusted_certificate_names_the_certificate() {
    let certificates = Certificates::new();
    let target = https(&certificates, |_| anthology()).await;
    let to = format!("{}/api/v1/health", target.url("https"));
    let server = TestServer::plain(move |_| redirect(to.clone())).await;
    let checked = check(&server.url("http"), APP, &net(None)).await;
    assert_eq!(
        checked,
        expected(Outcome::Certificate, target.url("https"), None)
    );
}

#[tokio::test]
async fn what_is_no_address_is_not_asked() {
    let checked = check("music.example.org/path", APP, &net(None)).await;
    assert_eq!(
        checked,
        Checked {
            outcome: Outcome::InvalidAddress,
            url: None,
            encrypted: false,
            version: None,
        }
    );
    assert_eq!(
        serde_json::to_value(checked).unwrap(),
        serde_json::json!({
            "outcome": "invalid_address", "url": null, "encrypted": false, "version": null
        })
    );
}
