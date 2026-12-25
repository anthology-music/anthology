//! How this computer appears among the user's devices.

use serde::Serialize;

#[derive(Debug, Serialize)]
pub struct DeviceInfo {
    pub name: String,
    pub platform: &'static str,
}

pub fn info() -> DeviceInfo {
    DeviceInfo {
        name: name(&gethostname::gethostname().to_string_lossy()),
        platform: if cfg!(windows) {
            "Windows"
        } else if cfg!(target_os = "macos") {
            "macOS"
        } else {
            "Linux"
        },
    }
}

/// The computer's name, within what the server accepts.
fn name(host: &str) -> String {
    let host = host.trim();
    let host = host.strip_suffix(".local").unwrap_or(host);
    if host.is_empty() {
        "Desktop".into()
    } else {
        host.chars().take(128).collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_name_is_the_host_name_without_the_local_domain() {
        assert_eq!(name("Studio-Mac.local"), "Studio-Mac");
        assert_eq!(name(""), "Desktop");
        assert_eq!(name(&"x".repeat(200)).len(), 128);
        assert!(!info().name.is_empty());
    }
}
