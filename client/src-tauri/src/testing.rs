//! Local servers and folders for the tests. Certificates are generated at run time.

use std::{
    fs,
    path::{Path, PathBuf},
    sync::{
        atomic::{AtomicU64, Ordering},
        Arc, Mutex,
    },
};

use rcgen::{
    BasicConstraints, CertificateParams, CertifiedIssuer, ExtendedKeyUsagePurpose, IsCa, KeyPair,
    KeyUsagePurpose,
};
use rustls::{
    pki_types::{PrivateKeyDer, PrivatePkcs8KeyDer},
    server::{ClientHello, ResolvesServerCert},
    sign::CertifiedKey,
    ServerConfig,
};
use tokio::{
    io::{AsyncRead, AsyncReadExt, AsyncWrite, AsyncWriteExt},
    net::{TcpListener, TcpStream},
};
use tokio_rustls::TlsAcceptor;

pub struct TempDir(PathBuf);

impl TempDir {
    pub fn new(name: &str) -> Self {
        static NEXT: AtomicU64 = AtomicU64::new(0);
        let path = std::env::temp_dir().join(format!(
            "anthology-{}-{name}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir_all(&path).unwrap();
        Self(path)
    }

    pub fn path(&self) -> &Path {
        &self.0
    }

    pub fn names(&self) -> Vec<String> {
        let mut names: Vec<String> = fs::read_dir(&self.0)
            .unwrap()
            .map(|entry| entry.unwrap().file_name().to_string_lossy().into_owned())
            .collect();
        names.sort();
        names
    }
}

impl Drop for TempDir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

/// An authority of this test run and the server certificate it signed for 127.0.0.1.
pub struct Certificates {
    pub authority: reqwest::Certificate,
    server: Arc<CertifiedKey>,
}

impl Certificates {
    pub fn new() -> Self {
        let authority_key = KeyPair::generate().unwrap();
        let mut authority = CertificateParams::new(Vec::new()).unwrap();
        authority.is_ca = IsCa::Ca(BasicConstraints::Unconstrained);
        authority.key_usages = vec![KeyUsagePurpose::KeyCertSign, KeyUsagePurpose::CrlSign];
        limit_validity(&mut authority);
        let authority = CertifiedIssuer::self_signed(authority, authority_key).unwrap();

        let key = KeyPair::generate().unwrap();
        let mut leaf = CertificateParams::new(vec!["127.0.0.1".into()]).unwrap();
        leaf.extended_key_usages = vec![ExtendedKeyUsagePurpose::ServerAuth];
        leaf.use_authority_key_identifier_extension = true;
        limit_validity(&mut leaf);
        let leaf = leaf.signed_by(&key, &authority).unwrap();
        let key = PrivateKeyDer::from(PrivatePkcs8KeyDer::from(key.serialize_der()));
        let signer = rustls::crypto::aws_lc_rs::sign::any_supported_type(&key).unwrap();
        Self {
            authority: reqwest::Certificate::from_der(authority.der()).unwrap(),
            server: Arc::new(CertifiedKey::new(vec![leaf.der().clone()], signer)),
        }
    }
}

/// Some systems refuse certificates that are valid for years.
fn limit_validity(params: &mut CertificateParams) {
    let now = time::OffsetDateTime::now_utc();
    params.not_before = now - time::Duration::days(1);
    params.not_after = now + time::Duration::days(30);
}

#[derive(Debug)]
struct Resolver(Option<Arc<CertifiedKey>>);

impl ResolvesServerCert for Resolver {
    fn resolve(&self, _: ClientHello<'_>) -> Option<Arc<CertifiedKey>> {
        self.0.clone()
    }
}

#[derive(Clone)]
pub struct Answer {
    head: String,
    body: Vec<u8>,
    /// `None`: declared by `Content-Length`; the connection then ends.
    framing: Option<Framing>,
}

#[derive(Clone, Copy)]
enum Framing {
    ShortOfLength,
    UnfinishedChunks,
    /// The connection stays open without an answer.
    Silence,
    /// The connection is closed without an answer.
    Hangup,
    Raw,
}

impl Answer {
    pub fn new(status: u16, body: &str) -> Self {
        Self {
            head: format!("HTTP/1.1 {status} X\r\nConnection: close\r\n"),
            body: body.into(),
            framing: None,
        }
    }

    pub fn header(mut self, name: &str, value: &str) -> Self {
        self.head.push_str(&format!("{name}: {value}\r\n"));
        self
    }

    /// Another status for an answer that is framed, before any header is added.
    pub fn status(mut self, status: u16) -> Self {
        self.head = format!("HTTP/1.1 {status} X\r\nConnection: close\r\n");
        self
    }

    fn framed(body: &str, framing: Framing) -> Self {
        let mut answer = Self::new(200, body);
        answer.framing = Some(framing);
        answer
    }

    pub fn cut_off(body: &str) -> Self {
        Self::framed(body, Framing::ShortOfLength)
    }

    pub fn cut_off_chunked(body: &str) -> Self {
        Self::framed(body, Framing::UnfinishedChunks)
    }

    pub fn silence() -> Self {
        Self::framed("", Framing::Silence)
    }

    pub fn hangup() -> Self {
        Self::framed("", Framing::Hangup)
    }

    /// Bytes that are not HTTP.
    pub fn raw(body: &str) -> Self {
        Self::framed(body, Framing::Raw)
    }

    async fn send(&self, stream: &mut (impl AsyncWrite + Unpin)) {
        let mut bytes = self.head.clone().into_bytes();
        match self.framing {
            None => {
                bytes.extend(format!("Content-Length: {}\r\n\r\n", self.body.len()).bytes());
                bytes.extend(&self.body);
            }
            Some(Framing::ShortOfLength) => {
                bytes.extend(format!("Content-Length: {}\r\n\r\n", self.body.len() + 9).bytes());
                bytes.extend(&self.body);
            }
            Some(Framing::UnfinishedChunks) => {
                bytes.extend(b"Transfer-Encoding: chunked\r\n\r\n");
                bytes.extend(format!("{:x}\r\n", self.body.len()).bytes());
                bytes.extend(&self.body);
                bytes.extend(b"\r\n");
            }
            Some(Framing::Silence) => std::future::pending().await,
            Some(Framing::Hangup) => return,
            Some(Framing::Raw) => bytes = self.body.clone(),
        }
        let _ = stream.write_all(&bytes).await;
        let _ = stream.shutdown().await;
    }
}

#[derive(Debug, Clone)]
pub struct Request {
    pub tls: bool,
    pub path: String,
    pub origin: Option<String>,
    pub authorization: Option<String>,
    pub range: Option<String>,
    pub if_range: Option<String>,
}

type Handler = Arc<dyn Fn(&Request) -> Answer + Send + Sync>;

/// A server on 127.0.0.1. With TLS it still answers plain HTTP on the same port, so that a test
/// can see a fallback that must not happen.
pub struct TestServer {
    port: u16,
    requests: Arc<Mutex<Vec<Request>>>,
    task: tokio::task::JoinHandle<()>,
}

pub enum Tls<'a> {
    None,
    With(&'a Certificates),
    /// Speaks TLS but has no certificate to present.
    NoCertificate,
}

impl TestServer {
    pub async fn plain(handler: impl Fn(&Request) -> Answer + Send + Sync + 'static) -> Self {
        Self::start(Tls::None, handler).await
    }

    pub async fn start(
        tls: Tls<'_>,
        handler: impl Fn(&Request) -> Answer + Send + Sync + 'static,
    ) -> Self {
        let resolver = match tls {
            Tls::None => None,
            Tls::With(certificates) => Some(Resolver(Some(certificates.server.clone()))),
            Tls::NoCertificate => Some(Resolver(None)),
        };
        let acceptor = resolver.map(|resolver| {
            let config = ServerConfig::builder_with_provider(Arc::new(
                rustls::crypto::aws_lc_rs::default_provider(),
            ))
            .with_safe_default_protocol_versions()
            .unwrap()
            .with_no_client_auth()
            .with_cert_resolver(Arc::new(resolver));
            TlsAcceptor::from(Arc::new(config))
        });
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let port = listener.local_addr().unwrap().port();
        let requests = Arc::new(Mutex::new(Vec::new()));
        let log = requests.clone();
        let handler: Handler = Arc::new(handler);
        let task = tokio::spawn(async move {
            while let Ok((stream, _)) = listener.accept().await {
                tokio::spawn(serve(
                    stream,
                    acceptor.clone(),
                    handler.clone(),
                    log.clone(),
                ));
            }
        });
        Self {
            port,
            requests,
            task,
        }
    }

    pub fn url(&self, scheme: &str) -> String {
        format!("{scheme}://{}", self.address())
    }

    pub fn address(&self) -> String {
        format!("127.0.0.1:{}", self.port)
    }

    pub fn requests(&self) -> Vec<Request> {
        self.requests.lock().unwrap().clone()
    }

    pub fn plain_requests(&self) -> usize {
        self.requests()
            .iter()
            .filter(|request| !request.tls)
            .count()
    }
}

impl Drop for TestServer {
    fn drop(&mut self) {
        self.task.abort();
    }
}

async fn serve(
    stream: TcpStream,
    acceptor: Option<TlsAcceptor>,
    handler: Handler,
    log: Arc<Mutex<Vec<Request>>>,
) {
    let mut first = [0];
    if stream.peek(&mut first).await.unwrap_or(0) == 0 {
        return;
    }
    // 22 opens a TLS handshake.
    match acceptor {
        Some(acceptor) if first[0] == 22 => {
            if let Ok(stream) = acceptor.accept(stream).await {
                respond(stream, true, handler, log).await;
            }
        }
        _ => respond(stream, false, handler, log).await,
    }
}

async fn respond(
    mut stream: impl AsyncRead + AsyncWrite + Unpin,
    tls: bool,
    handler: Handler,
    log: Arc<Mutex<Vec<Request>>>,
) {
    let mut head = Vec::new();
    let mut buffer = [0; 1024];
    while !head.windows(4).any(|window| window == b"\r\n\r\n") {
        match stream.read(&mut buffer).await {
            Ok(read) if read > 0 => head.extend_from_slice(&buffer[..read]),
            _ => return,
        }
        // Not HTTP, such as a TLS handshake at a server without TLS: answer as web servers do.
        if head.first() == Some(&22) {
            let _ = stream
                .write_all(b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\n\r\n")
                .await;
            let _ = stream.shutdown().await;
            return;
        }
    }
    let head = String::from_utf8_lossy(&head);
    let header = |name: &str| {
        head.lines().find_map(|line| {
            let (key, value) = line.split_once(':')?;
            key.eq_ignore_ascii_case(name)
                .then(|| value.trim().to_owned())
        })
    };
    let request = Request {
        tls,
        path: head.split(' ').nth(1).unwrap_or_default().to_owned(),
        origin: header("origin"),
        authorization: header("authorization"),
        range: header("range"),
        if_range: header("if-range"),
    };
    log.lock().unwrap().push(request.clone());
    handler(&request).send(&mut stream).await;
}
