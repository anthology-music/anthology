# Proposal

## Why

The desktop app shows nothing but "server not reachable" without a connection. Its users want to take albums and playlists with them, on a train or while the server is down. The settings for it (offline bitrate, offline limit) exist since `users-and-devices`, but no spec says what they do.

This change was first written before the desktop app existed; this version fits the app as it is.

## What Changes

- New domain `offline`, in the installed desktop app only:
  - Users mark albums and playlists for offline use on this computer; nothing else is stored.
  - The app downloads them in the background in the offline bitrate, goes on after interruptions and renews them when the library changes.
  - No fixed limit by default, but at least 5 GB of the disk stay free; users can set a limit of their own. Nothing that is marked is ever deleted to make room.
  - Without a connection the app shows the marked albums and playlists with a clear notice, plays them with a queue of its own and finds them by title, artist and album.
  - When the connection returns, the music plays on and the offline queue replaces the device's queue on the server.
  - Plays and favorites from the time without a connection are added later.
  - Several accounts on one computer share the files and see only their own content.
- `playback`: the play queue on the server has one exception, the app without a connection; the app plays its own file where it has the same one.
- `client-apps`: the app starts into its offline content; changing the server warns about what is removed.
- `users`: the offline bitrate is part of the settings per device; "server not reachable" leads to the offline content where there is some.

Decided by the maintainer: only marked content is shown without a connection; the offline queue wins; playlists can be heard but not edited; no fixed limit with 5 GB kept free; a simple offline search; no offline content in the browser.

Not part of this change (roadmap): editing playlists without a connection, the filter syntax of the search without a connection, offline video. Rules for Wi-Fi and metered connections come with the Android app, where they matter.

## Capabilities

### New Capabilities

- `offline`: albums and playlists on a user's own computer, playing them without a connection, and bringing plays, favorites and the queue back to the server.

### Modified Capabilities

- `users`: "Settings per user and device" and "Server not reachable".
- `client-apps`: "Desktop app" and "Changing the server".
- `playback`: "Play queue", "Playback on this device" and "Resume".

## Impact

- **Server:** new module `offline` (marks, what they contain, preparing files); `playback` takes over a queue; `personal_data` accepts plays and favorite changes with their time; `transcoding` gets a low priority. Migration 0034.
- **App:** a native file store and a file service reachable only from the computer itself (ADR 0027); a new client feature `offline`; the player gets a second kind of queue.
- **Dependencies:** the server part of `hyper` (probably with `hyper-util`), network features of `tokio` on all systems and a small crate for the free space of a disk; no copyleft.
- **Docs:** ADR 0027, data model, manual in both languages, walkthrough, roadmap, check by hand (A6).
- **Performance:** the offline page shows its first rows in 300 ms from the local index; transcodes for offline use leave room for listeners.
