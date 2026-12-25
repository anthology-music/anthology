//! Which pages the window may show: the app's own and no other (ADR 0025).

use reqwest::Url;

#[derive(Debug, PartialEq, Eq)]
pub enum Navigation {
    /// The app's own interface.
    Stay,
    /// A web address: the system's browser opens it.
    Browser,
    /// Anything else is dropped.
    Drop,
}

/// `windows` chooses the origin of the app; `dev` is the dev server of `tauri dev`.
pub fn navigation(url: &Url, windows: bool, dev: Option<&Url>) -> Navigation {
    let app = if windows {
        url.scheme() == "http" && url.host_str() == Some("tauri.localhost")
    } else {
        url.scheme() == "tauri" && url.host_str() == Some("localhost")
    };
    let own = app && url.port().is_none();
    if own || dev.is_some_and(|dev| dev.origin() == url.origin()) {
        Navigation::Stay
    } else if matches!(url.scheme(), "http" | "https") {
        Navigation::Browser
    } else {
        Navigation::Drop
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn decide(url: &str, windows: bool) -> Navigation {
        navigation(&Url::parse(url).unwrap(), windows, None)
    }

    #[test]
    fn only_the_origin_of_the_app_stays_in_the_window() {
        assert_eq!(
            decide("tauri://localhost/#/library", false),
            Navigation::Stay
        );
        assert_eq!(
            decide("http://tauri.localhost/index.html", true),
            Navigation::Stay
        );
    }

    #[test]
    fn web_addresses_open_in_the_browser() {
        for url in [
            "https://publisher.example/work/1",
            "http://192.168.1.10:8400/api/v1/media/images/1/large?sig=x",
            "http://localhost:9000/",
            "https://tauri.localhost/",
            "http://tauri.localhost:8080/",
            "http://tauri.localhost.example/",
        ] {
            assert_eq!(decide(url, true), Navigation::Browser, "{url}");
        }
        // The other system's own address is a web address like any other.
        assert_eq!(
            decide("http://tauri.localhost/", false),
            Navigation::Browser
        );
    }

    #[test]
    fn other_schemes_are_dropped() {
        for url in [
            "file:///etc/passwd",
            "data:text/html,x",
            "javascript:alert(1)",
            "blob:tauri://localhost/1",
            "mailto:someone@example.org",
            "tauri://elsewhere/",
            "about:blank",
        ] {
            assert_eq!(decide(url, false), Navigation::Drop, "{url}");
        }
    }

    #[test]
    fn the_dev_server_stays_during_development() {
        let dev = Url::parse("http://localhost:9000").unwrap();
        let url = Url::parse("http://localhost:9000/#/library").unwrap();
        assert_eq!(navigation(&url, false, Some(&dev)), Navigation::Stay);
    }
}
