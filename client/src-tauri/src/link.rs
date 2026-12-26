//! Links `anthology://connect?server=<origin>&code=<code>` (spec: client-apps, Connecting the
//! app from the browser). Any website can open such a link: it is read strictly, kept for the
//! interface and contacts nothing. Neither a link nor the app's arguments are ever logged.

use std::{
    ffi::OsString,
    fmt,
    sync::{Mutex, PoisonError},
};

use reqwest::Url;
use serde::Serialize;
use tauri::{AppHandle, Emitter, Manager, Runtime};

use crate::address;

const SCHEME: &str = "anthology";
/// More than any link with an address and a code.
const LONGEST_LINK: usize = 1024;
/// A code of 256 bits is 43 characters in Base64 and 64 in hexadecimal.
const LONGEST_CODE: usize = 128;

/// Tells the interface to ask for the link (`link_take`). It carries nothing.
pub const RECEIVED: &str = "connect-link";

#[derive(Clone, PartialEq, Eq, Serialize)]
pub struct ConnectLink {
    /// The server's origin, international names in punycode.
    pub server: String,
    pub code: String,
}

/// Not even a failed assertion or a debugging line shows a link.
impl fmt::Debug for ConnectLink {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str("ConnectLink { .. }")
    }
}

/// The link, if `text` is exactly one of ours: one `server` and one `code`, the server an
/// `http` or `https` origin without credentials, path or query.
pub fn parse(text: &str) -> Option<ConnectLink> {
    // `Url` would drop or encode these instead of refusing them.
    if text.len() > LONGEST_LINK || !text.chars().all(|c| c.is_ascii_graphic()) {
        return None;
    }
    let url = Url::parse(text).ok()?;
    let ours = url.scheme() == SCHEME
        && url.host_str() == Some("connect")
        && url.username().is_empty()
        && url.password().is_none()
        && url.port().is_none()
        // Some systems add the slash on the way.
        && matches!(url.path(), "" | "/")
        && url.fragment().is_none();
    if !ours {
        return None;
    }
    let (mut server, mut code) = (None, None);
    for (name, value) in url.query_pairs() {
        let slot = match &*name {
            "server" => &mut server,
            "code" => &mut code,
            _ => return None,
        };
        if slot.replace(value.into_owned()).is_some() {
            return None;
        }
    }
    let (server, code) = (server?, code?);
    let code_is_plain = !code.is_empty()
        && code.len() <= LONGEST_CODE
        && code
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || byte == b'-' || byte == b'_');
    // An address without a scheme would leave open whether it is encrypted.
    if !code_is_plain || !server.contains("://") || server.trim() != server {
        return None;
    }
    let server = address::candidates(&server)?;
    Some(ConnectLink {
        server: address::origin(server.first()?),
        code,
    })
}

/// The link among the arguments of a start (Windows and Linux): the program and one argument,
/// as the system opens a link.
pub fn from_arguments(arguments: impl IntoIterator<Item = OsString>) -> Option<ConnectLink> {
    let mut arguments = arguments.into_iter().skip(1);
    let only = arguments.next()?;
    if arguments.next().is_some() {
        return None;
    }
    parse(only.to_str()?)
}

/// The last link received and not yet taken. It lives in memory only.
#[derive(Default)]
pub struct Pending(Mutex<Option<ConnectLink>>);

impl Pending {
    pub fn put(&self, link: ConnectLink) {
        *self.0.lock().unwrap_or_else(PoisonError::into_inner) = Some(link);
    }

    pub fn take(&self) -> Option<ConnectLink> {
        self.0.lock().unwrap_or_else(PoisonError::into_inner).take()
    }
}

/// Keep the link for the interface and tell it. An interface that does not ask ignores it.
pub fn receive<R: Runtime>(app: &AppHandle<R>, link: ConnectLink) {
    #[cfg(feature = "proof")]
    crate::proof::link(app, &link);
    app.state::<Pending>().put(link);
    // Nobody may be listening yet: the interface also asks when it starts.
    let _ = app.emit(RECEIVED, ());
}

#[cfg(test)]
mod tests;
