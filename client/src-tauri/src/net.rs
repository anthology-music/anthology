//! The HTTP client of the native part. The system decides which certificates are trusted
//! (platform verifier); nothing here can switch that off.

use std::time::Duration;

use reqwest::{redirect::Policy, Client, ClientBuilder, Proxy};

/// Which way a request takes to the server.
#[derive(Clone, PartialEq, Eq)]
pub enum Route {
    /// What the client finds by itself: on Linux the proxy of the environment.
    Default,
    /// Without any proxy.
    #[cfg_attr(not(target_os = "linux"), allow(dead_code))]
    Direct,
    /// The address may hold a password: never log it.
    #[cfg_attr(not(target_os = "linux"), allow(dead_code))]
    Proxy(String),
}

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
        self.for_download_over(Route::Default)
    }

    pub fn for_download_over(&self, route: Route) -> reqwest::Result<Client> {
        let builder = self.builder().read_timeout(self.read_timeout);
        match route {
            Route::Default => builder,
            Route::Direct => builder.no_proxy(),
            Route::Proxy(address) => builder.no_proxy().proxy(Proxy::all(address)?),
        }
        .build()
    }
}
