# Design

## Context

- The interface is part of the app (ADR 0025); features ask `client/src/platform/` for abilities, never for the platform.
- The play queue lives on the server; the player (`client/src/features/playback/store.ts`) follows the stream `playback.state` and sends every skip over REST.
- Without a server the route guard shows the page `unreachable`; the session has no user then, although the refresh token is stored.
- `transcoding/delivery.py:decide` says what a device receives; `playback/api.py` turns that into signed addresses that live for an hour. A transcode that is still being written is streamed without a length.
- One recording can be in several albums; the client gets its metadata from the server, never from tags.

## Goals / Non-Goals

**Goals:** marked music plays reliably without a connection; nothing heard or marked in the meantime is lost; the later Android app reuses everything except the native file store.

**Non-Goals:** offline content in the browser, automatic offline content, video, editing playlists or tags without a connection, metered connections (Android change), encryption of the stored files.

## Decisions

### 1. Who owns what

| Part | Owner |
|---|---|
| Marks, content of a mark, preparing a file | server module `offline` |
| What a device receives for a track, with its signed address and file key | `playback/delivery.py`, used by the route `/playback/urls`, the zone player (`outputs/player.py`, which repeats the decision today) and `offline`; signer, transcoder and address builder are passed in, no request reaches a service |
| Taking over a queue | `playback.service` |
| Plays and favorite changes with their time, table `favorite_states` | `personal_data.service` |
| Files on disk, resuming, free space, file service, which account needs which file | Rust, `client/src-tauri/src/offline/` |
| Index, sync, connection state, pages | client feature `offline` |
| Local queue | client feature `playback`, as a second implementation behind the player |

On the server `offline` uses `playback`, `personal_data` (visibility of playlists), `library` and `users`; none of them imports `offline`.

The table `OfflineCopy` of the data model is dropped: only the app needs to know which files it has, and a report to the server could be wrong at any time.

### 2. File key

`{audio_file_id}-{variant}` with the variant `original`, `alac` or `aac-<bitrate>`. It names the audio a device receives, not the exact bytes: tags and cover inside the file may differ, and the app never shows them. The same recording in two albums or for two accounts is one file; a replaced original or another offline bitrate gives another key, which is how the app recognises a copy that has to be renewed. A changed title changes no key.

`POST /playback/urls` returns the key too. While connected, the app plays its own file if it has exactly this key, so the quality is never lower than what streaming would deliver.

### 3. Server API (module `offline`)

- `PUT` and `DELETE /api/v1/offline/marks/{release|playlist}/{id}`: marks of the requesting account and device, for every role. Unknown targets and playlists the user may not see give the same 404. Devices of the type `web` are refused (`not_an_app`); the type comes from the client, so this is a check of consistency, not a protection. Marking a playlist locks it, so that it cannot become private at the same moment.
- Stream `offline.marks`: target, title, artist or owner, cover, track count. Changes have the scope `DEVICE` with owner and device (`record_change` gets the device); the stream queries by `user_device_id`, because the scope alone compares only the device.
- `GET /api/v1/offline/marks/{type}/{id}/tracks?after=&limit=&known=`: the tracks in the order of the album or playlist with keyset pagination (at most 500), each as the library's track row plus `file_key` and an estimated `size_bytes` (the original's size, or duration × bitrate). The body carries two values. `revision` stands for the order (playlist: generation and time of the last change; album: its ordered tracks); if it changes between two pages, the app reads the mark again from the start. `version` is a hash of the rows of this page, file keys included; `known=<version>` gives an answer without rows. A replaced original, another quality, newly reported formats and corrected titles therefore change it. Visibility is checked on every read. (No HTTP entity tags: the apps' origins may neither send nor read those headers.)
- `POST /api/v1/offline/files` with at most three track IDs: per track `ready` with key and signed address, `preparing` or `unavailable` with a reason. The app asks again after a pause while a file is being prepared.
- `GET /api/v1/health` names the ability (`features: ["offline"]`). Versions are no reliable sign, because builds of `main` carry the version of the last release.

**Listeners first:** transcodes for offline use are started with `ensure(..., background=True)`. They pass a gate of their own with one place less than `transcode_parallel` (at least one), so that a listener always finds a slot when there are two or more. The gate comes **before** the row in the cache is written: until then the app gets `preparing`, and no other server process takes a waiting transcode for a stuck one. A listener who wants the same transcode finds no row and starts it at once; the waiting request finds the row at its turn and does nothing.

The offline bitrate decides (`null`: the streaming bitrate), together with the formats the device reported. Table `offline_marks` (`user_device_id`, `target_type`, `target_id`, `created_at`): the row of the user on the device survives signing out and the sign-in of another account, and so do the marks. Marks of a deleted album or playlist, or of one that is no longer shared with the user, disappear in the transaction that causes it, as entries of play queues do.

### 4. Sync of the app

One run at a time: read all marks of the signed-in account and their tracks, write the index, download what is missing, and only then remove files. Runs start after a connection, after a change of marks or of the offline settings, every 15 minutes, and by "Sync now". Signing out and changing the server stop a run. An interrupted run removes nothing.

- **Two keys per track:** the index keeps `wanted_key` (what the server names now) and `stored_key` (what is on the disk). `stored_key` moves to the new file only after that is complete. Playing uses `stored_key`.
- **Removing:** the native store keeps a list per account: for each track the stored and the wanted key, and the IDs of the covers. It is read when a lost index is built anew, so that an old copy that waits for its renewal is still known. The store removes a file only if it is on no list and is not being played. A lost index therefore never costs another account its files. The user can remove the lists of other accounts (spec: Overview of offline content); their outbox stays, and their next run compares its index with the files that are there.
- **Limit:** per account, the sum of the sizes of the files on its list. What is stored counts first, then the marks in the order they were made; a track that does not fit is skipped and its mark says how much is missing. A renewal needs room only for the difference, but both files exist for a moment. If it does not fit, the old copy stays and the mark says so. The real size replaces the estimate after the download.
- **Free space:** checked natively before each download and while it is written: below 5 GB the download stops. The limit protects the user's plan, this protects the computer.

### 5. Index: IndexedDB; files and outbox: native

The index is a database of its own (`anthology-offline|<server>`), apart from the cache of lists: marks, tracks per mark with both keys, the favorites of this content, the local queue, and the profile of the last account (ID, name, role; no token). Every row belongs to an account. SQLite in Rust would add a native dependency and a second query interface, and the Android app would need it again.

IndexedDB can be lost. A run then rebuilds the index from the server and finds the files by their names. What cannot be rebuilt is kept natively, next to the files: the lists of keys and the outbox (small JSON files per account, replaced as a whole like `server.json`).

### 6. Native file store

Folder `offline/<hash of the server's address>/` in the app's local data folder: `<key>` for complete files, `<key>.part` with `<key>.part.json` (entity tag) for others, `<image ID>` for covers in one size (600).

Commands (named in `capabilities/`): list, download (key and path; the address is resolved against the stored server as for `save_url`, redirects are not followed), cancel, remove, free space, clear, address of the file service. Keys are checked against a strict pattern, so that no name leaves the folder.

The accounts' lists and outboxes (decision 5) are files in the same folder, reached through commands of their own: read and write an account's list, remove the lists of the other accounts (outboxes stay), and read and write an account's outbox. Remove deletes what no list names; the client passes what is being played, and running downloads are kept too. Clear deletes outboxes as well, so it is not what "Remove everything" uses. One more command, refresh, serves the proxy (decision 7).

- **Resuming** uses `Range` with `If-Range` and the stored entity tag. The answers:
  - 206: goes on, after checking that `Content-Range` starts where the file ends;
  - 200: another file, for example after the tagger has written the copy; the part is discarded, but only if the answer names a length;
  - 416: the part was already whole; it is finished if its size equals the one in `Content-Range`, otherwise discarded.
- **Complete** means: the server named a length, exactly that many bytes arrived, and the file was synced and renamed. An answer without a length (a transcode that is still being written) is refused and tried again later.
- Leaving the app keeps `.part` files, unlike "Save as".
- **Changing the server** cancels the downloads and clears the folder before the new server is stored. What cannot be deleted then (an open file on Windows) is deleted at the next start, as is every folder of a server other than the current one. Both ways of changing the server ask first: the form and the link.

### 7. Playing local files (ADR 0027)

The web engine on Linux does not play audio from an address scheme of the app (WebKit bug 146351, Tauri issue 3725), and handing whole files over as blobs would hold hundreds of megabytes in memory. The app therefore serves its files over HTTP on the loopback address:

- bound to `127.0.0.1` only, on a port chosen by the system, started on first need;
- every path starts with a secret of 256 random bits, new at each start, never logged; everything else gets the same empty 404;
- only `GET` and `HEAD`, only names from the folder that match the pattern, with range requests; requests with another `Host` than its own address are refused; no CORS headers, no listing.

It uses the server part of `hyper`, no parser of our own. The files carry no extension, so the service tells their content type from their first bytes.

This is the way audio reaches the web engine today, so range requests and seeking are known to work. A proof on all three systems, with audio, covers and a configured proxy, comes first (task 1.1); if it fails, the design is revised before anything is built on it.

**Proxy.** The address holds the secret, so it must not be sent to a proxy that is configured when the address is handed out. The proof showed that WebKitGTK sends requests for the loopback address to the proxy when the settings of the system name no exception for it (`http_proxy` without `no_proxy`, or an emptied list of exceptions in GNOME; GNOME's own default has the exception). On Linux one function, `refresh(server)`, takes care of it. It asks the resolver of the system (`gio::ProxyResolver`), off the main thread and for at most 2 s, for `http://127.0.0.1:<port>/` (never with the secret: a resolver may be another process) and for the origin of the server, and decides:

| Loopback address | Server | Settings of the web engine |
|---|---|---|
| nothing but `direct://` | – | those of the system (the ordinary case) |
| anything else | first entry is a proxy | that proxy, exception `127.0.0.1` |
| anything else | first entry is `direct://` | no proxy |
| error or timeout | – | the last known proxy for this server, or none, exception `127.0.0.1` |

A resolver without a network must not keep offline content from playing, therefore an error leads to settings of our own and not to a refusal. The address is withheld only when the settings could not be applied (no window, no data manager, no answer of the main thread); offline content then does not play and the app says so.

`refresh` runs one at a time and applies only what differs from the last time, because the web engine may cut running requests when its proxy changes. It is called:

- before the address is handed out; the client asks for it before each track, not once per start;
- once the address was handed out, before the probes of decision 8 (interval, "network is back", loss of the live connection), so that a computer that left the network of its proxy finds the server again; its time does not count towards the time limit of the probe;
- while settings of our own are active, by `check_server` for the address it found, before the page asks the new server; if the change is given up, the next call uses the stored server again.

The page talks to one server only, so one proxy is enough; it applies to the WebSocket too. If the system gets a proxy without the exception while a track plays, that track may still ask it; the secret is worth nothing to another computer, because the service listens on the loopback address only. An address of a proxy may hold a password: it is passed on unchanged and never logged.

The HTTP client of the native part never asks for the loopback address, but on Linux it knows only the proxy of the environment. For the downloads of offline content it gets the one the resolver names for the server, so that what can be streamed can also be kept.

Rejected: setting `no_proxy` for the own process (covers only settings in the environment); settings of our own in every case (automatic configuration would be lost for users who have no problem); only withholding the address (as safe and simpler, but nobody with such settings could play offline; it is the fallback if the WebSocket does not work through settings of our own).

### 8. Connection state

**Probe:** `GET /api/v1/health` with a limit of two seconds. It succeeds only if Anthology answers; no answer, 502, 503, 504 and foreign answers (the sign-in page of a train's Wi-Fi) mean "no connection". A server that answers but refuses (signed out, account deactivated, protocol too old) is not "no connection": the app shows what it shows today.

It is asked
- at the start, before the refresh token is exchanged, so that an address that cannot be routed does not hold up the start;
- before every later renewal of the token;
- when the live connection has been down for ten seconds, when a request of the player fails or takes longer than five seconds, and when the audio reports an error;
- every 15 seconds while the app is offline, and when the system says that the network is back.

Two failed probes in a row start the offline mode; at the start of the app one is enough. It ends when a probe and the renewal of the session succeed, not only when the live connection is open: a server that was updated in the meantime may refuse the protocol, and the app then offers the update as today.

`/health` does not look at the database. A renewal that is answered with 5xx, or not within five seconds, therefore counts as no connection too. It is not aborted: a token that arrives late is still stored.

Only a client with the native file store, a stored refresh token, a stored profile of the same account and at least one mark enters it; everyone else sees what they see today. The session gets no fake user: the auth store exposes the account of the offline mode separately, and requests to the server stay impossible.

**Pages:** the notice appears at once. An open page stays as it is; navigating leads to the offline page or to the parts of the settings that work without a server. After a start without a connection the app shows the offline page. Footer and player hang on "an account is shown", not on the session, so that they are not mounted anew when the session returns.

### 9. Local queue

The player keeps its audio handling and talks to a queue behind one interface: the server's (today's code) or the local one (entries with track, title, artist, album and duration; current entry; position; at most 10,000; stored in the index so that a restart resumes).

- **Copy while connected:** the app reads its whole queue in windows of the existing stream `playback.queue`, anew for each `generation`, and follows its changes.
- **Connection lost:** the local queue takes over all entries, also those without a file: they are shown as not available and skipped. If the current track was streamed, it plays on as long as the audio has data; then the stored copy of the same track goes on at this position, whatever its quality, with a short gap at most. Without a stored copy the next stored entry follows. A skip that gets no answer is carried out locally if the entry it leads to is stored; from then on the player ignores the state stream. If the outage was too short for the offline mode, it sends the entry it plays (`PUT /playback/state`, with the server's ID from its copy, and with `counted` if it has counted this play itself) and follows the stream again after the answer.
- **Zone:** a device that controls a zone cannot reach it any more. Playing without a connection always happens on this computer.
- **Return:** if the local queue was used (something was started or played on), the app sends it: `POST /api/v1/playback/queue/takeover` with the track IDs in order, the index of the current one, the position, whether it plays, and whether its play has been counted. "Used" is stored, so that an app that is closed first hands the queue over at its next start, paused. If the local queue was not used, the server's queue stays as it is.
- **On the server** the takeover locks the user's device and then its own queue (never that of a controlled zone), keeps repeated tracks, drops those that no longer exist, lets go of a zone, which plays on, and answers with the new `generation` and current entry. If the current track is gone, the next one that exists becomes current at position 0.
- **Hand-over phase:** from the start of the offline mode until this answer the player ignores the state stream, because it still names the old queue or the zone. Then it adopts the new entry ID without touching the audio and accepts only rows of the new generation. If the current track was deleted, the audio plays to its end and the new current entry follows. Skips, seeks and the end of a track during the request act on the local queue, and the takeover is sent again. If it fails, the local queue goes on and the app tries again.
- **Leaving the app** writes the local position within the second that `finishUp()` has.

### 10. Outbox

Order after a connection, always: outbox, then takeover, then sync. The outbox belongs to its account and waits if another one signs in.

- **Plays:** counted locally by the rule of the server (half the track or four minutes) and stored with a random ID. `POST /api/v1/plays` takes at most 500 with ID, track, recording and time. `play_history.client_id` is unique per user; the insert ignores repetitions, and the statistics are raised only if a row was added. A deleted track falls back to its recording; without both the play is dropped. `last_played_at` only moves forward.
- **No double count:** the play of the track during which the connection broke carries its entry ID on the server; it is dropped if `counted_entry_id` of the device's queue is this entry, which covers a report whose answer was lost. The takeover says whether the current track has been counted and never counts itself. While it is on its way the app does not count the current track: after its success the server does, after a failure the app checks again.
- **Favorites:** `POST /api/v1/favorites/changes` with target, state and time; the outbox keeps only the last change per target. The change log cannot decide which change is later: it has the time of writing and forgets after a week. The new table `favorite_states` (`user_id`, `target_type`, `target_id`, `favorite`, `changed_at`) keeps the last change of the user, removals too; `set_favorite` always updates it and applies a change only if it is not older. Rows of deleted targets go with them.
- **Clocks:** each request carries the client's current time; the server uses the difference to its own, so a wrong clock does no harm, and never stores a time in the future.

### 11. Search

Over the index in memory, with the folding of `server/anthology/search/normalize.py`: every typed word must be the beginning of a word in title, artist or album. Both foldings are tested against the same file of examples. Typo tolerance and filters are not included.

## Risks / Trade-offs

- [Another program on the computer reads the file service] → only with the secret; a program of the same user can read the files anyway.
- [Files are readable outside the app, also those of another account on the same system user] → they are the shared library's music; the manual says so.
- [A deactivated or signed-out account keeps its offline content until the next contact] → unavoidable without a connection; at the next contact it is signed out and sees nothing.
- [Marking a large playlist makes the server transcode for hours] → at low priority; the transcode cache keeps its size limit.
- [The IndexedDB of a web engine is lost] → decision 5; only the local queue is gone.
- [The answer to a renewal of the sign-in is lost, and the server signs the device out when the old token comes again (users, Refresh token rotation)] → the probe before each renewal makes this rare. The offline content returns with the next sign-in. The rule itself is not weakened here.
- [Without a credential store the sign-in ends with the app] → a start without a connection then shows no offline content; the manual says so.

## Migration Plan

Migration 0034: tables `offline_marks` and `favorite_states` (filled from `favorites` with `created_at`), column `play_history.client_id` (nullable, unique with the user). Additive; older apps keep working. An app that meets a server without the feature in `/health` offers no marks.

Three pull requests: the server; the native part with its proof; the client with the manual and the archive. The first two can be built side by side.
