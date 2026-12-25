//! Addresses of servers: what a user may enter and the origin it stands for.

use reqwest::Url;

/// The addresses to try for what was entered, the encrypted one first; `None` if it is not an
/// address of a server. A path, a query and credentials are refused: a server below a path is
/// not supported.
pub fn candidates(input: &str) -> Option<Vec<Url>> {
    let input = input.trim();
    if input.is_empty() || input.chars().any(|c| c.is_whitespace() || c.is_control()) {
        return None;
    }
    if input.contains("://") {
        return Some(vec![server_url(input)?]);
    }
    Some(vec![
        server_url(&format!("https://{input}"))?,
        server_url(&format!("http://{input}"))?,
    ])
}

fn server_url(text: &str) -> Option<Url> {
    if text.contains('\\') {
        return None;
    }
    let url = Url::parse(text).ok()?;
    let plain = matches!(url.scheme(), "http" | "https")
        && url.host_str().is_some_and(|host| !host.is_empty())
        && url.username().is_empty()
        && url.password().is_none()
        && url.query().is_none()
        && url.fragment().is_none()
        && url.path() == "/";
    plain.then_some(url)
}

/// `scheme://host[:port]`, without a trailing slash and without the scheme's default port.
pub fn origin(url: &Url) -> String {
    url.origin().ascii_serialization()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn origins(input: &str) -> Option<Vec<String>> {
        candidates(input).map(|urls| urls.iter().map(origin).collect())
    }

    #[test]
    fn without_a_scheme_https_comes_before_http() {
        assert_eq!(
            origins(" music.example.org ").unwrap(),
            ["https://music.example.org", "http://music.example.org"]
        );
        assert_eq!(
            origins("192.168.1.10:8400").unwrap(),
            ["https://192.168.1.10:8400", "http://192.168.1.10:8400"]
        );
        assert_eq!(origins("[::1]:8400").unwrap()[0], "https://[::1]:8400");
    }

    #[test]
    fn a_scheme_is_the_only_one_tried() {
        assert_eq!(
            origins("HTTPS://Music.Example.org:443/").unwrap(),
            ["https://music.example.org"]
        );
        assert_eq!(origins("http://nas:8400").unwrap(), ["http://nas:8400"]);
    }

    #[test]
    fn paths_queries_credentials_and_other_schemes_are_refused() {
        for input in [
            "",
            "   ",
            "music.example.org/anthology",
            "https://music.example.org/a/",
            "music.example.org?x=1",
            "music.example.org?",
            "music.example.org#part",
            "user@music.example.org",
            "https://user:secret@music.example.org",
            "ftp://music.example.org",
            "tauri://localhost",
            "mailto:someone",
            "music example.org",
            "music.example.org\\path",
            "https://",
        ] {
            assert_eq!(origins(input), None, "{input:?}");
        }
    }
}
