//! The files of the offline content of one server (design.md of offline-sync, decisions 4 to 6):
//! `<key>` for complete files, `<key>.part` with `<key>.part.json` (entity tag) for others,
//! `<image ID>` for covers, and per account `<id>.list.json` (which files it needs) and
//! `<id>.outbox.json`. Only the file service's names reach the web engine.

use std::{
    collections::{BTreeMap, BTreeSet},
    fs,
    io::{self, Write},
    path::{Path, PathBuf},
    sync::Arc,
};

use reqwest::{header, Client, Response, StatusCode, Url};
use serde::{Deserialize, Serialize};

use crate::{
    failure::Failure,
    offline::file_service::{is_file_name, is_uuid},
};

/// What stays free on the disk (spec: offline, Storage space).
pub const MINIMUM_FREE: u64 = 5 * 1024 * 1024 * 1024;
/// Bytes written between two looks at the free space.
const LOOK_EVERY: u64 = 4 * 1024 * 1024;
const PART: &str = ".part";
const ETAG: &str = ".part.json";
const LIST: &str = ".list.json";
const OUTBOX: &str = ".outbox.json";

/// The free bytes of the disk a folder is on.
type FreeSpace = Arc<dyn Fn(&Path) -> io::Result<u64> + Send + Sync>;

/// The free space of the disk a folder is on, and how much of it has to stay.
#[derive(Clone)]
pub struct Space {
    pub minimum: u64,
    pub free: FreeSpace,
}

impl Default for Space {
    fn default() -> Self {
        Self {
            minimum: MINIMUM_FREE,
            free: Arc::new(|folder| fs4::available_space(folder)),
        }
    }
}

impl Space {
    /// Whether `more` bytes can be written and the minimum stays free.
    fn check(&self, folder: &Path, more: u64) -> Result<(), Failure> {
        let free = (self.free)(folder).map_err(|_| Failure::WRITE_FAILED)?;
        if free < self.minimum.saturating_add(more) {
            return Err(Failure::DISK_FULL);
        }
        Ok(())
    }
}

#[derive(Debug, Clone, Serialize, PartialEq, Eq)]
pub struct Entry {
    pub name: String,
    pub size: u64,
}

/// What is on the disk.
#[derive(Debug, Default, Serialize, PartialEq, Eq)]
pub struct Files {
    pub complete: Vec<Entry>,
    pub partial: Vec<Entry>,
}

/// The keys of one track: what is on the disk and what the server names now.
#[derive(Debug, Clone, Default, Serialize, Deserialize, PartialEq, Eq)]
pub struct Keys {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub stored: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub wanted: Option<String>,
}

/// The files one account needs.
#[derive(Debug, Clone, Default, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct List {
    /// By track ID.
    pub tracks: BTreeMap<String, Keys>,
    /// Image IDs.
    pub covers: BTreeSet<String>,
}

impl List {
    fn names(&self) -> impl Iterator<Item = &String> {
        self.tracks
            .values()
            .flat_map(|keys| [&keys.stored, &keys.wanted])
            .flatten()
            .chain(&self.covers)
    }
}

#[derive(Serialize, Deserialize)]
struct Tag {
    etag: String,
}

/// The name of a server's folder: its address is not a name of a folder.
pub fn folder_name(server: &str) -> String {
    // FNV-1a: it only has to tell the few servers of one computer apart.
    let hash = server
        .bytes()
        .fold(0xcbf2_9ce4_8422_2325_u64, |hash, byte| {
            (hash ^ u64::from(byte)).wrapping_mul(0x0100_0000_01b3)
        });
    format!("{hash:016x}")
}

/// Delete a folder as far as possible: what cannot be deleted now (an open file on Windows) is
/// left for the next start. A link is removed, not followed.
pub fn clear(folder: &Path) {
    let Ok(entries) = fs::read_dir(folder) else {
        return;
    };
    for entry in entries.flatten() {
        let path = entry.path();
        if entry.file_type().is_ok_and(|kind| kind.is_dir()) {
            clear(&path);
        } else {
            let _ = fs::remove_file(path);
        }
    }
    let _ = fs::remove_dir(folder);
}

/// Delete the folders of every server but `current`.
pub fn clear_others(root: &Path, current: &str) {
    let keep = folder_name(current);
    let Ok(entries) = fs::read_dir(root) else {
        return;
    };
    for entry in entries.flatten() {
        if entry.file_name().to_string_lossy() != keep.as_str() {
            clear(&entry.path());
        }
    }
}

/// The total of `Content-Range` and what stands before it: `5-9` of `bytes 5-9/10`, `*` after
/// 416.
fn content_range(response: &Response) -> Option<(&str, u64)> {
    let value = response
        .headers()
        .get(header::CONTENT_RANGE)?
        .to_str()
        .ok()?;
    let (part, total) = value.strip_prefix("bytes ")?.split_once('/')?;
    Some((part, total.parse().ok()?))
}

#[derive(Clone)]
pub struct Store {
    folder: PathBuf,
}

impl Store {
    pub fn new(folder: PathBuf) -> Self {
        Self { folder }
    }

    pub fn folder(&self) -> &Path {
        &self.folder
    }

    pub fn create(&self) -> Result<(), Failure> {
        fs::create_dir_all(&self.folder).map_err(|_| Failure::WRITE_FAILED)
    }

    fn path(&self, name: &str, suffix: &str) -> PathBuf {
        self.folder.join(format!("{name}{suffix}"))
    }

    /// Every file of the folder with its size; a missing folder is empty.
    fn entries(&self) -> Result<Vec<Entry>, Failure> {
        let entries = match fs::read_dir(&self.folder) {
            Ok(entries) => entries,
            Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(Vec::new()),
            Err(_) => return Err(Failure::UNAVAILABLE),
        };
        let mut found = Vec::new();
        for entry in entries {
            let entry = entry.map_err(|_| Failure::UNAVAILABLE)?;
            // A download may rename its file while the folder is read.
            let Ok(metadata) = entry.metadata() else {
                continue;
            };
            if metadata.is_file() {
                found.push(Entry {
                    name: entry.file_name().to_string_lossy().into_owned(),
                    size: metadata.len(),
                });
            }
        }
        found.sort_by(|a, b| a.name.cmp(&b.name));
        Ok(found)
    }

    pub fn files(&self) -> Result<Files, Failure> {
        let mut files = Files::default();
        for entry in self.entries()? {
            if is_file_name(&entry.name) {
                files.complete.push(entry);
            } else if let Some(name) = entry.name.strip_suffix(PART).filter(|n| is_file_name(n)) {
                files.partial.push(Entry {
                    name: name.to_owned(),
                    size: entry.size,
                });
            }
        }
        Ok(files)
    }

    fn account_file(&self, account: &str, suffix: &str) -> Result<PathBuf, Failure> {
        if account.len() == 36 && is_uuid(account) {
            Ok(self.path(account, suffix))
        } else {
            Err(Failure::REFUSED_PATH)
        }
    }

    /// `None` for a missing file; one that cannot be read or understood is an error.
    fn read<T: for<'de> Deserialize<'de>>(path: &Path) -> Result<Option<T>, Failure> {
        match fs::read(path) {
            Ok(content) => serde_json::from_slice(&content)
                .map(Some)
                .map_err(|_| Failure::UNAVAILABLE),
            Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(None),
            Err(_) => Err(Failure::UNAVAILABLE),
        }
    }

    /// Replaced as a whole: after a crash it is the old one or the new one.
    fn replace(&self, path: &Path, content: &impl Serialize) -> Result<(), Failure> {
        self.create()?;
        let content = serde_json::to_vec(content).map_err(|_| Failure::WRITE_FAILED)?;
        let mut temporary = path.as_os_str().to_owned();
        temporary.push(".new");
        let written = fs::File::create(&temporary)
            .and_then(|mut file| {
                file.write_all(&content)?;
                file.sync_all()
            })
            .and_then(|()| fs::rename(&temporary, path));
        written.map_err(|_| Failure::WRITE_FAILED)
    }

    pub fn list_of(&self, account: &str) -> Result<Option<List>, Failure> {
        Self::read(&self.account_file(account, LIST)?)
    }

    pub fn set_list(&self, account: &str, list: &List) -> Result<(), Failure> {
        let path = self.account_file(account, LIST)?;
        let tracks = list.tracks.keys().all(|id| id.len() == 36 && is_uuid(id));
        if !tracks || !list.names().all(|name| is_file_name(name)) {
            return Err(Failure::REFUSED_PATH);
        }
        self.replace(&path, list)
    }

    /// Remove the lists of every account but this one. Their outboxes stay.
    pub fn remove_other_lists(&self, account: &str) -> Result<(), Failure> {
        let own = self.account_file(account, LIST)?;
        for entry in self.entries()? {
            let path = self.folder.join(&entry.name);
            if entry.name.ends_with(LIST) && path != own {
                fs::remove_file(path).map_err(|_| Failure::WRITE_FAILED)?;
            }
        }
        Ok(())
    }

    pub fn outbox_of(&self, account: &str) -> Result<Option<serde_json::Value>, Failure> {
        Self::read(&self.account_file(account, OUTBOX)?)
    }

    pub fn set_outbox(
        &self,
        account: &str,
        outbox: Option<&serde_json::Value>,
    ) -> Result<(), Failure> {
        let path = self.account_file(account, OUTBOX)?;
        match outbox {
            Some(outbox) => self.replace(&path, outbox),
            None => match fs::remove_file(path) {
                Err(error) if error.kind() != io::ErrorKind::NotFound => Err(Failure::WRITE_FAILED),
                _ => Ok(()),
            },
        }
    }

    /// Delete every file, started download and cover that no account's list names and that is
    /// not in `keep` (what is played or downloaded). A list that cannot be read stops it:
    /// nothing may cost another account its files.
    pub fn remove_unused(&self, keep: &[String]) -> Result<(), Failure> {
        let entries = self.entries()?;
        let mut used: BTreeSet<String> = keep.iter().cloned().collect();
        for entry in &entries {
            if entry.name.ends_with(LIST) {
                let list: Option<List> = Self::read(&self.folder.join(&entry.name))?;
                used.extend(list.iter().flat_map(List::names).cloned());
            }
        }
        for entry in &entries {
            let name = entry
                .name
                .strip_suffix(ETAG)
                .or_else(|| entry.name.strip_suffix(PART))
                .unwrap_or(&entry.name);
            if is_file_name(name) && !used.contains(name) {
                fs::remove_file(self.folder.join(&entry.name))
                    .map_err(|_| Failure::WRITE_FAILED)?;
            }
        }
        Ok(())
    }

    fn discard(&self, name: &str) {
        let _ = fs::remove_file(self.path(name, ETAG));
        let _ = fs::remove_file(self.path(name, PART));
    }

    fn append(&self, name: &str) -> Result<fs::File, Failure> {
        fs::File::options()
            .append(true)
            .open(self.path(name, PART))
            .map_err(|_| Failure::WRITE_FAILED)
    }

    fn finish(&self, name: &str, file: fs::File) -> Result<(), Failure> {
        file.sync_all().map_err(|_| Failure::WRITE_FAILED)?;
        // Windows renames no open file.
        drop(file);
        fs::rename(self.path(name, PART), self.path(name, ""))
            .map_err(|_| Failure::WRITE_FAILED)?;
        let _ = fs::remove_file(self.path(name, ETAG));
        Ok(())
    }

    /// Fetch `url` into the file `name`, going on where an earlier try stopped. The file appears
    /// under its name only when it is complete: the server named a length and exactly that many
    /// bytes arrived. The client follows no redirect; `progress` gets bytes and total.
    pub async fn download(
        &self,
        client: &Client,
        url: Url,
        name: &str,
        space: &Space,
        mut progress: impl FnMut(u64, u64),
    ) -> Result<(), Failure> {
        if !is_file_name(name) {
            return Err(Failure::REFUSED_PATH);
        }
        if self.path(name, "").is_file() {
            return Ok(());
        }
        self.create()?;
        space.check(&self.folder, 0)?;
        // Without the entity tag nobody can say whether the rest still belongs to the part.
        let etag = Self::read::<Tag>(&self.path(name, ETAG))
            .ok()
            .flatten()
            .map(|tag| tag.etag);
        let size = fs::metadata(self.path(name, PART)).map_or(0, |part| part.len());
        let have = if etag.is_some() { size } else { 0 };

        let mut request = client.get(url);
        if let Some(etag) = etag.filter(|_| have > 0) {
            request = request
                .header(header::RANGE, format!("bytes={have}-"))
                .header(header::IF_RANGE, etag);
        }
        // Errors are not logged: they name the signed address.
        let mut response = request.send().await.map_err(|_| Failure::CONNECTION_LOST)?;
        let status = response.status();
        if status.is_redirection() {
            return Err(Failure::REDIRECTED);
        }
        let (start, total) = match status {
            StatusCode::OK => (0, response.content_length().ok_or(Failure::NOT_READY)?),
            StatusCode::PARTIAL_CONTENT if have > 0 => match content_range(&response) {
                Some((part, total)) if total > have && part == format!("{have}-{}", total - 1) => {
                    (have, total)
                }
                _ => {
                    self.discard(name);
                    return Err(Failure::CHANGED);
                }
            },
            StatusCode::RANGE_NOT_SATISFIABLE if have > 0 => {
                if content_range(&response).is_some_and(|(_, total)| total == have) {
                    return self.finish(name, self.append(name)?);
                }
                self.discard(name);
                return Err(Failure::CHANGED);
            }
            _ => return Err(Failure::HTTP_STATUS),
        };
        space.check(&self.folder, total - start)?;

        let mut file = if start == 0 {
            // A weak tag does not say that the bytes are the same.
            let etag = response
                .headers()
                .get(header::ETAG)
                .and_then(|value| value.to_str().ok())
                .filter(|etag| !etag.starts_with("W/"))
                .map(str::to_owned);
            // The old tag goes before the old bytes and the new one comes after them.
            self.discard(name);
            let file =
                fs::File::create(self.path(name, PART)).map_err(|_| Failure::WRITE_FAILED)?;
            if let Some(etag) = etag {
                self.replace(&self.path(name, ETAG), &Tag { etag })?;
            }
            file
        } else {
            self.append(name)?
        };

        let mut received = start;
        let mut looked = start;
        progress(received, total);
        while let Some(chunk) = response
            .chunk()
            .await
            .map_err(|_| Failure::CONNECTION_LOST)?
        {
            let length = chunk.len() as u64;
            if received + length > total {
                self.discard(name);
                return Err(Failure::CHANGED);
            }
            if received + length - looked >= LOOK_EVERY {
                space.check(&self.folder, length)?;
                looked = received + length;
            }
            file.write_all(&chunk).map_err(|_| Failure::WRITE_FAILED)?;
            received += length;
            progress(received, total);
        }
        if received != total {
            return Err(Failure::CONNECTION_LOST);
        }
        self.finish(name, file)
    }
}

#[cfg(test)]
mod tests;
