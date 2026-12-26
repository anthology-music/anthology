//! The files of the offline content over HTTP on the loopback address (ADR 0027): the web engine
//! on Linux plays no audio from an address scheme of the app (WebKit bug 146351).
//!
//! Bound to `127.0.0.1` on a port the system chooses. Every path starts with a secret of 256
//! random bits that is new at each start and is never logged. Only `GET` and `HEAD` of a file of
//! the folder whose name is a file key or an image ID are answered, with range requests;
//! everything else gets the same empty 404. No CORS headers, no listing.

use std::{
    convert::Infallible,
    io::{self, SeekFrom},
    net::{Ipv4Addr, SocketAddr},
    path::{Path, PathBuf},
    pin::Pin,
    sync::Arc,
    task::{Context, Poll},
    time::Duration,
};

use hyper::{
    body::{Body, Bytes, Frame, SizeHint},
    header::{self, HeaderValue},
    server::conn::http1,
    service::service_fn,
    Method, Request, Response, StatusCode,
};
use hyper_util::rt::{TokioIo, TokioTimer};
use tokio::{
    io::{AsyncRead, AsyncReadExt, AsyncSeekExt, ReadBuf},
    net::{TcpListener, TcpStream},
};

/// Bytes read from a file at a time.
const CHUNK: usize = 64 * 1024;
/// Bytes of a file that say what it is.
const HEAD: usize = 16;

/// The running service; dropping it stops it.
pub struct FileService {
    address: SocketAddr,
    secret: String,
    accepting: tokio::task::JoinHandle<()>,
}

struct Served {
    folder: PathBuf,
    /// The only `Host` that is answered: a name that resolves to this computer is not it.
    host: String,
    secret: String,
}

impl FileService {
    /// Serve the files of `folder`. Must run inside the async runtime.
    pub async fn start(folder: PathBuf) -> io::Result<Self> {
        let listener = TcpListener::bind((Ipv4Addr::LOCALHOST, 0)).await?;
        let address = listener.local_addr()?;
        let secret = random_secret()?;
        let served = Arc::new(Served {
            folder,
            host: address.to_string(),
            secret: secret.clone(),
        });
        let accepting = tokio::spawn(accept(listener, served));
        Ok(Self {
            address,
            secret,
            accepting,
        })
    }

    pub fn address(&self) -> SocketAddr {
        self.address
    }

    /// The address every file name is appended to. It holds the secret: never log it.
    pub fn base(&self) -> String {
        format!("http://{}/{}/", self.address, self.secret)
    }
}

impl Drop for FileService {
    fn drop(&mut self) {
        self.accepting.abort();
    }
}

fn random_secret() -> io::Result<String> {
    let mut bytes = [0u8; 32];
    getrandom::fill(&mut bytes).map_err(|_| io::Error::other("no random numbers"))?;
    Ok(bytes.iter().map(|byte| format!("{byte:02x}")).collect())
}

async fn accept(listener: TcpListener, served: Arc<Served>) {
    // Ends the connections with the service.
    let mut connections = tokio::task::JoinSet::new();
    loop {
        match listener.accept().await {
            Ok((stream, _)) => {
                connections.spawn(connection(stream, served.clone()));
            }
            // Out of descriptors and the like: it may pass.
            Err(_) => tokio::time::sleep(Duration::from_millis(100)).await,
        }
        while connections.try_join_next().is_some() {}
    }
}

async fn connection(stream: TcpStream, served: Arc<Served>) {
    let answer = service_fn(move |request| {
        let served = served.clone();
        async move { Ok::<_, Infallible>(respond(&served, &request).await) }
    });
    // An error names neither address nor file, and a web engine that stops reading is no news.
    let _ = http1::Builder::new()
        .timer(TokioTimer::new())
        .serve_connection(TokioIo::new(stream), answer)
        .await;
}

/// A file key (`{audio_file_id}-{variant}`) or an image ID, nothing else: no name with a
/// separator, a dot or an escape gets near the folder.
pub fn is_file_name(name: &str) -> bool {
    if !name.is_ascii() || name.len() < 36 || !is_uuid(&name[..36]) {
        return false;
    }
    let variant = &name[36..];
    match variant {
        "" | "-original" | "-alac" => true,
        _ => variant.strip_prefix("-aac-").is_some_and(|bitrate| {
            (1..=4).contains(&bitrate.len()) && bitrate.bytes().all(|b| b.is_ascii_digit())
        }),
    }
}

/// The lowercase form the server writes.
pub fn is_uuid(text: &str) -> bool {
    text.bytes().enumerate().all(|(at, byte)| match at {
        8 | 13 | 18 | 23 => byte == b'-',
        _ => byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte),
    })
}

/// Compares without ending at the first difference.
fn same(left: &str, right: &str) -> bool {
    left.len() == right.len()
        && left
            .bytes()
            .zip(right.bytes())
            .fold(0, |all, (a, b)| all | (a ^ b))
            == 0
}

/// The file a request asks for, if it may ask.
fn requested<'a, T>(served: &Served, request: &'a Request<T>) -> Option<&'a str> {
    if !matches!(*request.method(), Method::GET | Method::HEAD) {
        return None;
    }
    let mut hosts = request.headers().get_all(header::HOST).iter();
    let (host, None) = (hosts.next()?, hosts.next()) else {
        return None;
    };
    if host.as_bytes() != served.host.as_bytes() || request.uri().query().is_some() {
        return None;
    }
    let (secret, name) = request.uri().path().strip_prefix('/')?.split_once('/')?;
    (same(secret, &served.secret) && is_file_name(name)).then_some(name)
}

async fn respond<T>(served: &Served, request: &Request<T>) -> Response<FileBody> {
    let Some(name) = requested(served, request) else {
        return not_found();
    };
    match file(&served.folder.join(name), request).await {
        Ok(response) => response,
        Err(_) => not_found(),
    }
}

fn status(status: StatusCode) -> Response<FileBody> {
    let mut response = Response::new(FileBody::Empty);
    *response.status_mut() = status;
    response
        .headers_mut()
        .insert(header::CONTENT_LENGTH, HeaderValue::from(0));
    response
}

fn not_found() -> Response<FileBody> {
    status(StatusCode::NOT_FOUND)
}

async fn file<T>(path: &Path, request: &Request<T>) -> io::Result<Response<FileBody>> {
    // No link leads out of the folder.
    if !tokio::fs::symlink_metadata(path).await?.is_file() {
        return Ok(not_found());
    }
    let mut file = tokio::fs::File::open(path).await?;
    let length = file.metadata().await?.len();
    let mut head = [0; HEAD];
    let mut filled = 0;
    while filled < HEAD {
        match file.read(&mut head[filled..]).await? {
            0 => break,
            read => filled += read,
        }
    }
    let kind = content_type(&head[..filled]);
    let get = *request.method() == Method::GET;
    // A range counts for GET only (RFC 9110).
    let range = match request.headers().get(header::RANGE) {
        Some(value) if get => value.to_str().ok().and_then(|value| range(value, length)),
        _ => None,
    };
    let (start, count) = match range {
        Some(Range::Part { start, end }) => (start, end - start + 1),
        Some(Range::Unsatisfiable) => {
            let mut response = status(StatusCode::RANGE_NOT_SATISFIABLE);
            content_range(&mut response, &format!("bytes */{length}"));
            return Ok(response);
        }
        None => (0, length),
    };
    let body = if get {
        file.seek(SeekFrom::Start(start)).await?;
        FileBody::File {
            file,
            remaining: count,
            buffer: vec![0; CHUNK].into_boxed_slice(),
        }
    } else {
        FileBody::Empty
    };
    let mut response = Response::new(body);
    if range.is_some() {
        *response.status_mut() = StatusCode::PARTIAL_CONTENT;
        content_range(
            &mut response,
            &format!("bytes {start}-{}/{length}", start + count - 1),
        );
    }
    let headers = response.headers_mut();
    headers.insert(header::CONTENT_TYPE, HeaderValue::from_static(kind));
    headers.insert(header::CONTENT_LENGTH, HeaderValue::from(count));
    headers.insert(header::ACCEPT_RANGES, HeaderValue::from_static("bytes"));
    // The web engine must keep neither a second copy of a file nor the address with the secret.
    headers.insert(header::CACHE_CONTROL, HeaderValue::from_static("no-store"));
    Ok(response)
}

fn content_range(response: &mut Response<FileBody>, value: &str) {
    if let Ok(value) = HeaderValue::from_str(value) {
        response.headers_mut().insert(header::CONTENT_RANGE, value);
    }
}

#[derive(Debug, PartialEq, Eq)]
enum Range {
    Part { start: u64, end: u64 },
    Unsatisfiable,
}

/// One range of bytes; `None` for what is to be ignored (several ranges, other units, nonsense),
/// which gets the whole file.
fn range(value: &str, length: u64) -> Option<Range> {
    let (first, last) = value.strip_prefix("bytes=")?.trim().split_once('-')?;
    let number = |text: &str| {
        (!text.is_empty() && text.bytes().all(|b| b.is_ascii_digit()))
            .then(|| text.parse::<u64>().unwrap_or(u64::MAX))
    };
    let (start, end) = if first.is_empty() {
        let suffix = number(last)?;
        if suffix == 0 {
            return Some(Range::Unsatisfiable);
        }
        (length.saturating_sub(suffix), length.saturating_sub(1))
    } else {
        let start = number(first)?;
        let end = if last.is_empty() {
            u64::MAX
        } else {
            number(last)?
        };
        if end < start {
            return None;
        }
        (start, end.min(length.saturating_sub(1)))
    };
    Some(if start >= length {
        Range::Unsatisfiable
    } else {
        Range::Part { start, end }
    })
}

/// The files carry no extension, and a web engine may want to be told what it gets: the first
/// bytes say it. The formats of originals and transcodes (spec: transcoding) and of covers.
fn content_type(head: &[u8]) -> &'static str {
    let at = |from: usize, mark: &[u8]| head.get(from..from + mark.len()) == Some(mark);
    match head {
        _ if at(0, b"fLaC") => "audio/flac",
        _ if at(0, b"ID3") => "audio/mpeg",
        _ if at(0, b"OggS") => "audio/ogg",
        _ if at(4, b"ftyp") => "audio/mp4",
        _ if at(0, b"RIFF") && at(8, b"WAVE") => "audio/wav",
        _ if at(0, b"RIFF") && at(8, b"WEBP") => "image/webp",
        _ if at(0, b"FORM") && (at(8, b"AIFF") || at(8, b"AIFC")) => "audio/aiff",
        _ if at(0, b"\x89PNG") => "image/png",
        [0xff, 0xd8, 0xff, ..] => "image/jpeg",
        // AAC without a container, then the frames of MPEG audio.
        [0xff, second, ..] if second & 0xf6 == 0xf0 => "audio/aac",
        [0xff, second, ..] if second & 0xe0 == 0xe0 && second & 0x06 != 0 => "audio/mpeg",
        _ => "application/octet-stream",
    }
}

/// Nothing, or `remaining` bytes of a file from where it stands.
enum FileBody {
    Empty,
    File {
        file: tokio::fs::File,
        remaining: u64,
        buffer: Box<[u8]>,
    },
}

impl Body for FileBody {
    type Data = Bytes;
    type Error = io::Error;

    fn poll_frame(
        self: Pin<&mut Self>,
        context: &mut Context<'_>,
    ) -> Poll<Option<Result<Frame<Bytes>, io::Error>>> {
        let Self::File {
            file,
            remaining,
            buffer,
        } = self.get_mut()
        else {
            return Poll::Ready(None);
        };
        if *remaining == 0 {
            return Poll::Ready(None);
        }
        let wanted =
            usize::try_from(*remaining).map_or(buffer.len(), |left| left.min(buffer.len()));
        let mut read = ReadBuf::new(&mut buffer[..wanted]);
        match Pin::new(file).poll_read(context, &mut read) {
            Poll::Pending => Poll::Pending,
            Poll::Ready(Err(error)) => Poll::Ready(Some(Err(error))),
            // Shorter than announced: the connection must not look complete.
            Poll::Ready(Ok(())) if read.filled().is_empty() => {
                Poll::Ready(Some(Err(io::ErrorKind::UnexpectedEof.into())))
            }
            Poll::Ready(Ok(())) => {
                *remaining -= read.filled().len() as u64;
                Poll::Ready(Some(Ok(Frame::data(Bytes::copy_from_slice(read.filled())))))
            }
        }
    }

    fn is_end_stream(&self) -> bool {
        matches!(self, Self::Empty | Self::File { remaining: 0, .. })
    }

    fn size_hint(&self) -> SizeHint {
        match self {
            Self::Empty => SizeHint::with_exact(0),
            Self::File { remaining, .. } => SizeHint::with_exact(*remaining),
        }
    }
}

#[cfg(test)]
mod tests;
