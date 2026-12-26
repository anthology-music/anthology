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
    /// This app cannot replace itself; `update_state` says why.
    pub const NOT_INSTALLABLE: Failure = Failure::new("not_installable");
    /// The server gave no update, or its download broke off.
    pub const UPDATE_FAILED: Failure = Failure::new("update_failed");
    /// An update that the app will not install: its signature, its version or its address.
    pub const UPDATE_REFUSED: Failure = Failure::new("update_refused");

    /// The download would leave too little free space.
    pub const DISK_FULL: Failure = Failure::new("disk_full");
    /// The server names no length yet: the file is still being made.
    pub const NOT_READY: Failure = Failure::new("not_ready");
    /// The file on the server is not the one a download started with.
    pub const CHANGED: Failure = Failure::new("changed");
    /// This file is being downloaded already.
    pub const BUSY: Failure = Failure::new("busy");
    pub const CANCELLED: Failure = Failure::new("cancelled");

    const fn new(code: &'static str) -> Self {
        Self { code }
    }
}
