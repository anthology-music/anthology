//! `check_server`: asks `/api/v1/health` with the app's origin and says what is there.
//!
//! HTTPS is preferred. A certificate error ends the attempt: it never leads to HTTP.

use std::{error::Error as _, io};

use reqwest::{header, Client, Response, StatusCode, Url};
use rustls::AlertDescription;
use serde::{Deserialize, Serialize};

use crate::{
    address::{self, origin},
    net::Net,
};

const HEALTH: &str = "/api/v1/health";
/// More than any answer of `/health`.
const LARGEST_ANSWER: usize = 16 * 1024;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Outcome {
    Ok,
    Certificate,
    NotAnthology,
    TooOld,
    Unreachable,
    InvalidAddress,
    InsecureRedirect,
}

#[derive(Debug, PartialEq, Eq, Serialize)]
pub struct Checked {
    pub outcome: Outcome,
    /// The origin the outcome is about, after a redirect the final one.
    pub url: Option<String>,
    pub encrypted: bool,
    pub version: Option<String>,
}

impl Checked {
    fn new(outcome: Outcome, url: Option<&Url>, version: Option<String>) -> Self {
        Self {
            outcome,
            url: url.map(origin),
            encrypted: url.is_some_and(|url| url.scheme() == "https"),
            version,
        }
    }
}

/// What one request to one origin found.
#[derive(Debug)]
enum Probe {
    /// Anthology answered; `allowed` says whether the app may read its answers.
    Anthology {
        version: String,
        allowed: bool,
    },
    /// Something else answered.
    Other,
    /// The certificate was rejected, or there is none.
    Certificate,
    /// The port speaks TLS, but no connection came about, or an answer broke off. No reason
    /// to try without TLS.
    Refused,
    /// Refused, no answer, or the port speaks no TLS.
    Silent,
    /// A gateway error: a reverse proxy whose server is restarting.
    Down,
    Redirect(String),
}

#[derive(Deserialize)]
struct Health {
    status: String,
    version: String,
}

pub async fn check(address: &str, app_origin: &str, net: &Net) -> Checked {
    let Some(candidates) = address::candidates(address) else {
        return Checked::new(Outcome::InvalidAddress, None, None);
    };
    let Ok(client) = net.for_check() else {
        eprintln!("check_server: no HTTP client");
        return Checked::new(Outcome::Unreachable, candidates.first(), None);
    };
    let mut result = Checked::new(Outcome::Unreachable, candidates.first(), None);
    for url in &candidates {
        let probe = probe(&client, url, app_origin).await;
        // Only silence leads on to the next way.
        let silent = matches!(probe, Probe::Silent);
        result = settle(&client, url, app_origin, probe).await;
        if !silent {
            break;
        }
    }
    result
}

/// Turn a probe into the answer, following one redirect.
async fn settle(client: &Client, url: &Url, app_origin: &str, first: Probe) -> Checked {
    let Probe::Redirect(location) = first else {
        return verdict(url, first);
    };
    // Checked like an entered address: only the origin may differ.
    let Some(target) = url
        .join(HEALTH)
        .and_then(|base| base.join(&location))
        .ok()
        .filter(is_health_address)
    else {
        return Checked::new(Outcome::NotAnthology, Some(url), None);
    };
    if url.scheme() == "https" && target.scheme() == "http" {
        return Checked::new(Outcome::InsecureRedirect, Some(url), None);
    }
    let second = probe(client, &target, app_origin).await;
    verdict(&target, second)
}

fn is_health_address(url: &Url) -> bool {
    matches!(url.scheme(), "http" | "https")
        && url.username().is_empty()
        && url.password().is_none()
        && url.query().is_none()
        && url.path() == HEALTH
}

fn verdict(url: &Url, probe: Probe) -> Checked {
    let (outcome, version) = match probe {
        Probe::Anthology { version, allowed } => {
            let outcome = if allowed {
                Outcome::Ok
            } else {
                Outcome::TooOld
            };
            (outcome, Some(version))
        }
        Probe::Other | Probe::Redirect(_) => (Outcome::NotAnthology, None),
        Probe::Certificate => (Outcome::Certificate, None),
        Probe::Refused | Probe::Silent | Probe::Down => (Outcome::Unreachable, None),
    };
    Checked::new(outcome, Some(url), version)
}

async fn probe(client: &Client, url: &Url, app_origin: &str) -> Probe {
    let Ok(health) = url.join(HEALTH) else {
        return Probe::Other;
    };
    let request = client.get(health).header(header::ORIGIN, app_origin);
    match request.send().await {
        Ok(response) => read(response, app_origin).await,
        Err(error) => failed(&error),
    }
}

async fn read(mut response: Response, app_origin: &str) -> Probe {
    let status = response.status();
    if matches!(
        status,
        StatusCode::BAD_GATEWAY | StatusCode::SERVICE_UNAVAILABLE | StatusCode::GATEWAY_TIMEOUT
    ) {
        return Probe::Down;
    }
    if matches!(status.as_u16(), 301 | 302 | 303 | 307 | 308) {
        return response
            .headers()
            .get(header::LOCATION)
            .and_then(|value| value.to_str().ok())
            .map_or(Probe::Other, |value| Probe::Redirect(value.to_owned()));
    }
    if status != StatusCode::OK {
        return Probe::Other;
    }
    let allowed = response
        .headers()
        .get(header::ACCESS_CONTROL_ALLOW_ORIGIN)
        .is_some_and(|value| value == app_origin || value == "*");
    let mut body = Vec::new();
    loop {
        match response.chunk().await {
            Ok(Some(chunk)) if body.len() + chunk.len() <= LARGEST_ANSWER => {
                body.extend_from_slice(&chunk);
            }
            Ok(Some(_)) => return Probe::Other,
            Ok(None) => break,
            Err(_) => return Probe::Refused,
        }
    }
    match serde_json::from_slice::<Health>(&body) {
        Ok(health) if health.status == "ok" => Probe::Anthology {
            version: health.version,
            allowed,
        },
        _ => Probe::Other,
    }
}

/// Why no answer came. The error itself is not logged: it names the address.
fn failed(error: &reqwest::Error) -> Probe {
    let mut source = error.source();
    while let Some(cause) = source {
        if let Some(tls) = cause.downcast_ref::<rustls::Error>() {
            return tls_failed(tls);
        }
        if let Some(http) = cause.downcast_ref::<hyper::Error>() {
            if http.is_parse() {
                return Probe::Other;
            }
        }
        // `io::Error::source` skips the error it wraps.
        source = match cause
            .downcast_ref::<io::Error>()
            .and_then(io::Error::get_ref)
        {
            Some(inner) => Some(inner),
            None => cause.source(),
        };
    }
    Probe::Silent
}

fn tls_failed(error: &rustls::Error) -> Probe {
    use rustls::Error;
    match error {
        // Not TLS at all: a server without encryption answers like this.
        Error::InvalidMessage(_) => Probe::Silent,
        Error::InvalidCertificate(_)
        | Error::NoCertificatesPresented
        // The platform verifiers report some certificate faults only this way.
        | Error::General(_)
        | Error::Other(_) => Probe::Certificate,
        // What servers send that have no certificate to present.
        Error::AlertReceived(
            AlertDescription::HandshakeFailure
            | AlertDescription::AccessDenied
            | AlertDescription::InternalError
            | AlertDescription::UnrecognisedName,
        ) => Probe::Certificate,
        _ => Probe::Refused,
    }
}

#[cfg(test)]
mod tests;
