//! What a command rejects with: a code of the closed list, never free text of the system.

use serde::Serialize;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
pub struct Failure {
    pub code: &'static str,
}

impl Failure {
    /// The credential store cannot keep the sign-in.
    pub const UNAVAILABLE: Failure = Failure::new("unavailable");
    pub const WRITE_FAILED: Failure = Failure::new("write_failed");
    pub const REFUSED_PATH: Failure = Failure::new("refused_path");
    pub const REDIRECTED: Failure = Failure::new("redirected");
    pub const HTTP_STATUS: Failure = Failure::new("http_status");
    pub const CONNECTION_LOST: Failure = Failure::new("connection_lost");

    const fn new(code: &'static str) -> Self {
        Self { code }
    }
}
