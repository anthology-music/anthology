//! The HTTP client of the native part. The system decides which certificates are trusted
//! (platform verifier); nothing here can switch that off.

use std::time::Duration;

use reqwest::{redirect::Policy, Client, ClientBuilder};

/// What tests change about the client; the app uses the default.
#[derive(Clone)]
pub struct Net {
    /// Time to open a connection, the TLS handshake included.
    pub connect_timeout: Duration,
    /// Time for one request of the server check.
    pub check_timeout: Duration,
    /// Silence after which a download counts as broken off.
    pub read_timeout: Duration,
    /// Authorities trusted in addition to the system's: a test authority.
    #[cfg(test)]
    pub extra_roots: Vec<reqwest::Certificate>,
}

impl Default for Net {
    fn default() -> Self {
        Self {
            connect_timeout: Duration::from_secs(5),
            check_timeout: Duration::from_secs(10),
            read_timeout: Duration::from_secs(60),
            #[cfg(test)]
            extra_roots: Vec::new(),
        }
    }
}

impl Net {
    /// A client that follows no redirect by itself.
    fn builder(&self) -> ClientBuilder {
        let builder = Client::builder()
            .redirect(Policy::none())
            .referer(false)
            .connect_timeout(self.connect_timeout);
        // A proxy of the developer's environment must not stand between the tests and their
        // local servers.
        #[cfg(test)]
        let builder = builder
            .no_proxy()
            .tls_certs_merge(self.extra_roots.iter().cloned());
        builder
    }

    pub fn for_check(&self) -> reqwest::Result<Client> {
        self.builder().timeout(self.check_timeout).build()
    }

    pub fn for_download(&self) -> reqwest::Result<Client> {
        self.builder().read_timeout(self.read_timeout).build()
    }
}
