//! Saving files: from the configured server, or bytes of the interface. A file appears under
//! its name only when it is complete.

use std::{
    fs,
    io::Write,
    path::{Path, PathBuf},
    sync::{
        atomic::{AtomicU64, Ordering},
        Mutex, MutexGuard, PoisonError,
    },
};

use reqwest::{Client, Url};

use crate::failure::Failure;

const API: &str = "/api/v1/";
/// Bytes; what common file systems allow is 255.
const LONGEST_NAME: usize = 200;

/// The address of `path` at the server: a path below `/api/v1/`, never a whole address. The
/// path is resolved first (`..`, also encoded); encoded separators are refused, because a
/// proxy or the server may decode them later.
pub fn resolve(server: &str, path: &str) -> Option<Url> {
    if !path.starts_with('/')
        || path.starts_with("//")
        || path.contains(['\\', '#'])
        || path.chars().any(char::is_control)
    {
        return None;
    }
    let base = Url::parse(server).ok()?;
    let url = base.join(path).ok()?;
    let resolved = url.path().to_ascii_lowercase();
    let hidden = ["%2e", "%2f", "%5c", "%25", "%00"]
        .iter()
        .any(|code| resolved.contains(code));
    (url.origin() == base.origin() && resolved.starts_with(API) && !hidden).then_some(url)
}

/// A suggested name reduced to a file name every system accepts.
pub fn file_name(suggested: &str) -> String {
    let last = suggested.rsplit(['/', '\\']).next().unwrap_or_default();
    let cleaned: String = last
        .chars()
        .filter(|&c| {
            !(c.is_control()
                || "<>:\"|?*".contains(c)
                // Marks that reorder text would disguise the extension.
                || matches!(c, '\u{200e}' | '\u{200f}' | '\u{202a}'..='\u{202e}' | '\u{2066}'..='\u{2069}'))
        })
        .collect();
    let trimmed = cleaned.trim_matches(|c: char| c == '.' || c.is_whitespace());
    if trimmed.is_empty() {
        return "download".into();
    }
    let mut name = shortened(trimmed);
    // Names of devices on Windows, with any extension.
    let stem = name
        .split('.')
        .next()
        .unwrap_or_default()
        .to_ascii_uppercase();
    let device = matches!(stem.as_str(), "CON" | "PRN" | "AUX" | "NUL")
        || (stem.len() == 4
            && (stem.starts_with("COM") || stem.starts_with("LPT"))
            && stem.ends_with(|c: char| c.is_ascii_digit()));
    if device {
        name.insert(0, '_');
    }
    name
}

/// Cut to the longest name, keeping a short extension.
fn shortened(name: &str) -> String {
    if name.len() <= LONGEST_NAME {
        return name.into();
    }
    let extension = name
        .rfind('.')
        .map(|at| &name[at..])
        .filter(|extension| extension.len() <= 16)
        .unwrap_or_default();
    let mut end = LONGEST_NAME - extension.len();
    while !name.is_char_boundary(end) {
        end -= 1;
    }
    format!("{}{extension}", &name[..end])
}

/// The temporary files of this process that are being written: quitting stops the downloads
/// without running their clean-up, so it removes them itself.
pub struct Partials(Mutex<Vec<PathBuf>>);

pub static PARTIALS: Partials = Partials(Mutex::new(Vec::new()));

impl Partials {
    fn paths(&self) -> MutexGuard<'_, Vec<PathBuf>> {
        self.0.lock().unwrap_or_else(PoisonError::into_inner)
    }

    fn forget(&self, path: &Path) {
        self.paths().retain(|other| other != path);
    }

    /// Delete them all; their downloads then fail.
    pub fn remove(&self) {
        for path in self.paths().drain(..) {
            let _ = fs::remove_file(path);
        }
    }
}

/// A temporary file next to the target; removed unless it is moved there.
struct Partial<'a> {
    all: &'a Partials,
    path: PathBuf,
    file: Option<fs::File>,
    done: bool,
}

impl<'a> Partial<'a> {
    fn create(all: &'a Partials, target: &Path) -> Result<Self, Failure> {
        static NEXT: AtomicU64 = AtomicU64::new(0);
        let path = target.with_file_name(format!(
            ".anthology-{}-{}.part",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        let file = fs::File::options()
            .write(true)
            .create_new(true)
            .open(&path)
            .map_err(|_| Failure::WRITE_FAILED)?;
        all.paths().push(path.clone());
        Ok(Self {
            all,
            path,
            file: Some(file),
            done: false,
        })
    }

    fn write(&mut self, bytes: &[u8]) -> Result<(), Failure> {
        let file = self.file.as_mut().ok_or(Failure::WRITE_FAILED)?;
        file.write_all(bytes).map_err(|_| Failure::WRITE_FAILED)
    }

    fn finish(mut self, target: &Path) -> Result<(), Failure> {
        let file = self.file.take().ok_or(Failure::WRITE_FAILED)?;
        file.sync_all().map_err(|_| Failure::WRITE_FAILED)?;
        // Windows renames no open file.
        drop(file);
        fs::rename(&self.path, target).map_err(|_| Failure::WRITE_FAILED)?;
        self.done = true;
        self.all.forget(&self.path);
        Ok(())
    }
}

impl Drop for Partial<'_> {
    fn drop(&mut self) {
        if !self.done {
            drop(self.file.take());
            let _ = fs::remove_file(&self.path);
            self.all.forget(&self.path);
        }
    }
}

pub fn save_bytes(target: &Path, bytes: &[u8]) -> Result<(), Failure> {
    let mut partial = Partial::create(&PARTIALS, target)?;
    partial.write(bytes)?;
    partial.finish(target)
}

/// Stream `url` to `target`. The client follows no redirect and sends no token: the address is
/// signed. `progress` gets the bytes received and the total, if the server names it.
pub async fn fetch(
    client: &Client,
    url: Url,
    target: &Path,
    mut progress: impl FnMut(u64, Option<u64>),
) -> Result<(), Failure> {
    // Errors are not logged: they name the signed address.
    let mut response = client
        .get(url)
        .send()
        .await
        .map_err(|_| Failure::CONNECTION_LOST)?;
    let status = response.status();
    if status.is_redirection() {
        return Err(Failure::REDIRECTED);
    }
    if !status.is_success() {
        return Err(Failure::HTTP_STATUS);
    }
    let total = response.content_length();
    let mut partial = Partial::create(&PARTIALS, target)?;
    let mut received = 0;
    progress(received, total);
    while let Some(chunk) = response
        .chunk()
        .await
        .map_err(|_| Failure::CONNECTION_LOST)?
    {
        partial.write(&chunk)?;
        received += chunk.len() as u64;
        progress(received, total);
    }
    if total.is_some_and(|total| total != received) {
        return Err(Failure::CONNECTION_LOST);
    }
    partial.finish(target)
}

#[cfg(test)]
mod tests;
