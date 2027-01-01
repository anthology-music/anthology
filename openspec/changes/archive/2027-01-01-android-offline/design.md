# Design

## Context

- `offline-sync` built marks, sync, index, pages and search for the desktop app; its native part (Rust) owns the files. `platform().offlineFiles` is the whole contract between them.
- On Android the web view runs no JavaScript about a minute after the screen is off (proof of `android-app`). The sync, the connection state and the queue without a connection are JavaScript today.
- The app's player (`PlayerCore`) tells a `QueueSource` one thing at a time and follows its answers. `HttpQueueSource` asks `POST /playback/progress` with a ticket that lives for 24 hours after its last use.
- The setting `wifi_only_sync` (per user and device, default on) exists and has no effect yet.
- Facts from Android's documentation, read on 2027-01-01:
  - Since Android 14 there are user-initiated data transfer jobs: no quota, a notification is required, they can be scheduled only while the app is visible, and the system stops and repeats them when their network goes. They need `RUN_USER_INITIATED_JOBS`.
  - Foreground services of the type `dataSync` may run for 6 hours in 24 since Android 15. Before Android 14 such a service is the way.
  - A foreground service runs without the permission for notifications; its notification is then visible only in the system's task manager.
  - **Not answered there:** whether such a job runs in a network without the internet or through a VPN, what swiping the app away does to it, and whether a job needs the permission for notifications.
- Task 2.1 answered these in emulators on 2027-01-01 (decision 3, "What the proof observed"). The most important: a job is judged only against the app's **default** network, and a socket that is not bound to a network uses the default one, whatever the request asked for.

## Goals / Non-Goals

**Goals:** everything that has to happen with the screen off happens without the interface; the interface, the index and the sync stay the ones of the desktop app; a phone without offline content behaves exactly as today.

**Non-Goals:** see proposal.md.

## Decisions

### 1. Who does what

| Part | Responsible for |
|---|---|
| Server | marks, content of a mark, files; order of the queue and counting while there is a connection |
| Interface (shared with the desktop app) | marks, reading their content, index, limit, which files are missing, removing files, pages, search, favorites |
| Kotlin: file store | files, lists of the accounts, outboxes, free space: the same rules as `store.rs` |
| Kotlin: download job | fetching a list of files that the interface has made, network rules, notification |
| Kotlin: queue source | a copy of the queue, which entries are stored, going on without a connection, plays made meanwhile, handing back |

Reading and planning a sync needs the interface; it takes seconds and starts while the app is visible. What takes long is native.

*Rejected:* the whole sync in Kotlin (a second index, a second plan of the limit, the pages would read from the native part); only keeping the web view awake (rejected in `android-app`); Media3's `DownloadManager` (its cache has keys and removal rules of its own, and the lists of several accounts do not fit).

### 2. File store

Folder `offline/<hash of the server's address>/` in the app's private files (`filesDir`), which no backup contains (the existing rules exclude it) and which disappears with the app. Names, parts, entity tags, lists, outboxes and the meaning of every answer to a range request are those of `store.rs`. The table of cases for answers of the server moves into a JSON file that both test suites read, as for the server check.

- **Free space:** 1 GB has to stay (the desktop keeps 5 GB). `StorageManager.getAllocatableBytes` is not used, because it counts caches of other apps.
- **Covers for the interface:** `address()` names the app's own origin. `MainActivity`'s web view client answers `GET` for `/_offline/<name>` with a file from the folder if the name is a file key or image ID; nothing else is answered, and the page is the only one that can ask. Capacitor's own way to files (`_capacitor_file_`) is not used: it takes any path. Audio is never played by the web view here.
- **What is played** is known to the native part itself: `remove` keeps the files of the current and the prepared entry and everything the current order names, whatever the interface passes.
- **Changing the server** ends the job, clears the folder, the copy of the queue and the outboxes, as on the desktop.

### 3. Downloads

`OfflineFiles` gets the optional member `order(files)`. Where it exists, `runSync` hands over what it has planned and finishes at once; the desktop app downloads itself as before. An order holds the account, for each file its wanted key, size and tracks, the covers, and whether only unmetered connections are allowed.

- **Handing over ends the run.** Removing unused files is safe then, because the account's list names the old copy (`stored`) and the new one (`wanted`), and both are kept. Otherwise a job that waits for Wi-Fi for days would hold up every later sync.
- The order is stored next to the files. There is one at a time: a new one replaces it, also an empty one, and a file that is being downloaded goes on if the new order names it too. Stopping a run, losing the connection and changing a setting never cancel the order; signing out, another account, another server and "Stop" do. `order` answers when downloads that the new order does not name have stopped.
- **What the job has done** is a state that can be read (`files done, bytes, waiting for Wi-Fi, failures per file, ended`), with an event while the app is visible. When an order has ended, a run takes the result into the index and hands over nothing, or a track that cannot be delivered would be ordered again without end. Failures and a full disk are shown from this state until the next order. Files that failed are ordered again by the usual runs, after "Stop" only as described below.
- **Who writes the account's list:** the native part, on a request of the interface or by itself. If the server names another key than planned, the job adds it to the list and the order before it downloads; a complete file becomes `stored` there at once. A key that the current order names stays in the list as far as one of the two places is free when the interface writes it; in every case the order itself keeps the file.
- **The job** is a user-initiated data transfer job from Android 14 on, below that a foreground service `dataSync` with a wake lock. Both run the same Kotlin class. It fetches covers first, then three files at a time, and repeats as `runSync` does (being prepared: again after 3 s; changed: up to three times).
- An order that is made while the app is not visible (a sync while music plays) is stored, and its job is scheduled the next time the app is visible, because the system demands that.
- **Network:** the request is built with `NetworkRequest.Builder`: not metered or any, without demanding the internet, because a server at home may be reached without it, and with `NOT_VPN` removed, or a job never starts behind a VPN (`setRequiredNetworkType` keeps it). When its network goes, the system stops the job and starts it again with the next suitable one, also if the app is closed by then.
- **Every connection and name lookup is bound to the network that the job was given.** Without this the system sends a download that waits for Wi-Fi over mobile data, when the Wi-Fi has no internet.
- **The default network decides.** Android starts a job only if the app's default network suits it. Below Android 14 the service follows the same rule (`registerDefaultNetworkCallback`, checked against the request): it pauses while the network does not suit, for up to ten minutes, and then ends. So beside working mobile data, a Wi-Fi without the internet is used only if the user has chosen to stay connected to it. Interface and player use the default network too. The maintainer agreed to this on 2027-01-01; the manual explains it, with the two ways out (switch mobile data off, or stay connected to the Wi-Fi in Android).
- **Metered** is what the system says: mobile data, a hotspot of another phone, a Wi-Fi that the user declared as metered (not on Android 8, where the system does not report it), and a VPN whose app does not say otherwise.
- **An unfinished order is scheduled again at every start of the app,** unless a job for it runs: after the process was killed the system may wait long before it starts a job again. "Stop" in the system's task manager removes the job without telling the app; the next start goes on then too.
- **A lost connection** is tried again within the run, until three are lost in a row without a file stored in between; only then the system is left to start the job again. On API 35 with the screen off it had not done so 3.5 minutes after the job's delay of 30 s.
- **Notification** with title, number of files and "Stop". After "Stop" nothing is downloaded until the app is started anew, neither by the sync that runs every 15 minutes nor by a new mark. Only "Sync now", which asks for exactly that, goes on earlier. The permission for notifications is asked for at the first mark; a refusal changes nothing else.
- Nothing wakes the app to look for news.

**Access:** the interface's tokens live for minutes, and the sign-in must not be renewed by two parts: the interface writes the refresh token too and could replace a newer one. `POST /offline/ticket` (normal sign-in) issues a ticket as for the player: signed with the media key for one path, bound to user and device, at most 24 hours, renewed by every use, checked against the session. It is sent in the header `Anthology-Download-Ticket`. It opens only `POST /offline/downloads`: `{track_ids}` (none to three) → `{files, images, ticket}`. `files` is what `/offline/files` answers, by the same service function; `images` is a signed grant for images. The ticket is stored with the order, sealed with the key of the Keystore as the sign-in is, because the system may start the job in a new process. A refused ticket ends the job; the next sync brings a new one.

**What the proof observed** (task 2.1, 2027-01-01). Proof build only (a probe that was removed once the downloads had tests of their own): one slow file, fetched by a user-initiated job (API 35 and 37.2) or by a foreground service `dataSync` (API 26, the app's `minSdk`, and forced on 35 and 37.2 where said). AOSP emulator images without Google's services, in a container without internet. The VPN was a test app whose only host exists inside its tunnel. No real phone was used.

| Question | User-initiated job (35, 37.2) | Foreground service |
|---|---|---|
| Network without the internet, neither `INTERNET` nor `VALIDATED` demanded | runs (a control that demands them never starts) if that network is the default | runs (26); bound to it, also beside a default mobile network (26, 35, 37.2) |
| Mobile data validated and default, Wi-Fi without internet joined by itself, `NOT_METERED` | **never starts**, though the Wi-Fi satisfies the request; starts when mobile data goes off | starts. Bound: over Wi-Fi. **Unbound: over mobile data** (26, 35, 37.2) |
| The same, any network | runs over mobile data | 26: over mobile data |
| VPN, `NOT_VPN` removed from the request | reaches the tunnel (split tunnel bound and unbound, full tunnel unbound) | reaches it (26) |
| VPN, the builder's default (`NOT_VPN` kept) | **never starts** | reaches it (26): the request is only a gate there |
| VPN that did not call `setMetered(false)`, `NOT_METERED` | never starts; `setMetered(false)`: starts | not tried |
| App swiped from the recent apps | goes on in the same process (on 35 the task was removed with `am stack remove`, as the emulator's launcher ignored swipes) | goes on (26, the card closed with its "X") |
| Screen off, renderer stopped, forced deep doze | goes on | goes on (26, 35; no renderer was running) |
| `POST_NOTIFICATIONS` refused | runs; nothing in the shade; quick settings say "1 app is active" with "Stop" | the same (35); the permission does not exist on 26 |
| Network metered, and unmetered again | stops (reason `CONSTRAINT_CONNECTIVITY`) and starts again, also with the process gone and the screen off | Wi-Fi off and on: pauses and resumes (26). A Wi-Fi **declared** metered kept `NOT_METERED` on 26 |
| Process killed (`kill -9`) | the job is kept; restarted at once at times, else **ready but not started** for as long as watched (up to 10 minutes) until a constraint changed or the app was opened | restarted by the system after a growing delay (about 1.5, then 6 minutes); goes on |
| "Stop" in the task manager | process ended, job removed, no callback; opening the app does not bring it back | not tried |

Also seen: the emulator did not rejoin a Wi-Fi without internet by itself after its metered setting changed; the AOSP image of API 26 has no usable web view, so only the proof ran there, not the app.

**Not known:** manufacturers' builds and a real phone; a reboot (nothing is persisted yet); a real VPN app, and whether the common ones say `setMetered(false)`; API 27 to 34; what a declared metered Wi-Fi does between 27 and 34; how long a killed job waits on a device in daily use; the 6 hours of `dataSync` and the ten minutes below Android 14, which come from documentation or are this design's own rule.

The bullets above follow from this. Not tried: the rule of the default network below Android 14.

### 4. One queue for stored and streamed tracks

`StoredQueueSource` stands between `PlayerCore` and `HttpQueueSource`: it answers from the server or, without one, from the device. This is not hidden from the core: the contract between the two grows. Without stored files of the account the source passes everything through, and the requests are the same as today.

**What the contract gets**

| Addition | Why |
|---|---|
| `Progress.at`: the entry the core is at now | the core goes on to a prepared entry by itself; the source must not send it back or cut it off |
| `Progress.playId`: the ID of the play of the entry that the request is about, for a change the one that was left | one play is one ID, whoever counts it (see Counting) |
| `Progress.starved`: sound is wanted and there is none because of the network, `now` or for 15 seconds (`long`) | the only way to leave an entry that will not come |
| `Address.identity`: the stream, or the name of a stored file | decides between going on in the same file and loading another one |
| source → core: `askAgain()` | the source learned something while the core waited |
| source → core: `rename(old, new)` | new entry IDs after a takeover, in everything the core and the engine keep (current, prepared, jobs, missing, next, the media items), without touching the audio |
| `canGoOn` instead of `ticket` | stored tracks play without a ticket |

**While connected**

- The source keeps a copy of the queue: `GET /playback/player/queue?after=&limit=` with the player's ticket, at most 500 entries a page by key → entry ID, track ID, recording ID, title, artist, album, duration, cover, and for each page `generation` and `queue_version`. It starts with the page at the current entry, which is used at once; the rest follows. Another version while reading starts it over.
- The answer of `progress` carries `queue_version` too. If it differs from the copy's, the copy is read anew, at most once in ten seconds. If the connection is lost before the copy is complete and the user then changes the queue, the entries that were not read are missing from it.
- `queue_version` is a new integer of `play_queues`, raised in `_rewritten`, in `_entries_changed`, and with an update of its own for every queue that loses deleted tracks. Each page reads it in the same transaction.
- An entry counts as stored if the file of `stored` or of `wanted` in the account's list exists: files that came while the interface slept are only `wanted` there.
- Before a request the source sends `stored: {entry_id: file_key}` for the entries it asks addresses for. If that is what the server would deliver, the answer names the key without an address, and no transcode starts. The source puts the file's address into the answer.
- **Stored copies first** (setting `prefer_offline`, on by default, on every kind of connection): it takes the stored file whatever its key and asks for no address. If the answer then names an entry that is not stored, it asks once more, with addresses, before it answers the core. With the setting off only a file with the wanted key is taken, as the desktop app did so far. The interface passes the setting on with the account's list, so that it holds without the interface.

**Changing between stream and file.** Two files of the same track are never mixed, not even with the same key, because tags and covers inside may differ. Same identity: the address is renewed as today. Another identity for the prepared entry: it is prepared anew. Another identity for the current entry: it stays as it is while it sounds; if the stream starves, the stored copy is loaded at this position.

**Without a connection**

- The source decides by its own requests, not by the interface's state. A request without an answer, or a system without a network, leads to the state "alone". Then it answers from the copy and the store. As the next entry it names the one that really follows: with its file if it is stored, else without an address. A stream of that entry that is prepared already stays prepared, because it may hold enough to play. Only `starved` and "next" lead past an entry that is not stored.
- It tries the server again when the system reports a network, every 15 seconds while sound is wanted, when the app becomes visible, and at once for `hold` and "play", for `hold` also when the core holds nothing.
- **A stream that runs dry.** The core tells it twice, in every case (the current track starves, the prepared one never starts, the track is over and nothing is prepared): when the sound stops for lack of the network, and after 15 seconds without sound. To the first the source answers only with the stored copy of the same entry, to the second also with the next stored one. Both go ahead of an unanswered change of the same entry.
- If only entries follow that are not stored, there is no answer: the core waits for its ten minutes as today. If no entry follows at all, the queue is over, and the answer says so.
- **"Next" and "previous"** pressed while alone do not wait: they take the place of an unanswered change of the same entry, go first, lead to the next stored entry and never into a prepared stream.
- **The queue stays whole.** Entries that were passed over remain at their place and are listed in the snapshot as not stored. "Previous" leads to the stored entry before while alone, and with a connection to every entry, also to those that were passed over.
- A stored file that cannot be read is taken from the list of stored ones and the source asked again, before the core counts the entry as missing. A prepared file that fails is not a failure of the current track.

**Counting.** The app counts a play by the rule of the server while it is alone and writes it with its `playId`, the time, track and recording to `<account>.plays.json` before it answers. The source makes the ID when *another* entry becomes current, keeps it with the entry on the device and uses it again when the same entry is loaded anew, also after a restart. `progress` carries the same ID; the server passes it to the listener that counts, which stores it as `client_id`. The unique index that exists then makes one play of both, in whatever order and however often they arrive: a skip whose answer was lost, a return sent twice, a track played across the return. Nothing of it is kept in the queue: a count without an ID, by another client, must not meet an old one. The desktop app keeps its way (`counted`, `entry_id`).

**Kept on the device,** per account: the copy, the current entry, the position (every 15 seconds and at every stop), the `playId`, and whether the user changed the queue. After an end of the process the next start shows that track, paused.

**Return**

`POST /playback/player/return` (the player's ticket): `{now, plays, at, queue}` → the answer of `progress`.

- One transaction that locks the user device, then the queue, and then adds the plays: the order of `progress`, `takeover` and `select_output`. The route calls `playback.service` and `personal_data.service`, as it may; neither learns of the other.
- `at: {generation, entry_id, track_id, position_ms, playing, play_id}` if the user has not changed the queue while alone. If the entry is gone, the generation is the same and the track no longer exists, the server says so and the source hands over the whole queue. If the track still exists, the user removed the entry and the report of it may have been lost: the server's queue wins and only the plays are added. The same holds if the generation is another one, because the queue was replaced meanwhile, for example by an album whose start was not answered.
- `queue: {track_ids, current, position_ms, playing, play_id}` if the user has started or changed something while alone: `takeover`.
- If the device controls a zone: with `at` the plays are added and the answer says `zone`, which ends the player; with `queue` the device lets go of the zone, which plays on.
- At most 500 plays; more go ahead in requests of their own. What the server refuses for good (400, 422) is sent one by one, and only the refused play is dropped, as the outbox does. A queue refused for good is given up for the server's.
- **Its answer is never passed on as the answer to a waiting request.** During the return the source goes on answering from the device. If the core has moved on or the queue was changed meanwhile, the return is sent again. Then `rename`, and the waiting request goes to the server.
- **The current track was deleted meanwhile:** until it has ended, the source keeps naming it as the current one and the server's current entry as the next; then it asks without a skip.

**Ticket.** It lives for 24 hours or as long as a rotated key is accepted. The server answers `revoked` only for a correctly signed ticket whose sign-in has ended, else `invalid_ticket`. Only Anthology's `revoked` stops the player. With `invalid_ticket` the source stays alone; the snapshot says that a ticket is needed, and the interface brings one the next time it runs. The checks of the core for `ticket` (`hold`, `play`, `onFailure`, `onEnded`, `clear`, `send`) become checks for `canGoOn`.

**Engine.** `file:` addresses go to a source that opens only names of the store's folder, past the code that waits for unfinished streams. Cover images of stored tracks come from the store for the lock screen too.

*Rejected:* a second player logic for stored tracks (the rules of repeated and late answers would exist twice); the interface hands the queue over (it may be ended right after starting an album, and deleted tracks change the queue without it); waiting inside the source (it does not learn that a prepared stream is starving); longer tickets (a lost phone).

### 5. The interface

- The controller of `features/offline` runs on Android as on the desktop: reachability, offline mode, pages, favorites, sync. `refresh()` has nothing to do there.
- **The queue belongs to the native part.** The snapshot gets `alone`, the entries that are not stored, and whether a ticket is needed. For the time without a connection `AppPlayer` gets `startStored(tracks, start)`, `insertStored(mode, tracks)`, `playStored(id)`, `removeStored(id)` and `storedQueue()`. The store's own `local` queue, its copy of the server's queue and its audio functions are for the desktop app only. The rules of `localQueue.ts` exist a second time in Kotlin; a JSON table of cases is shared by both test suites.
- In the offline mode the store sends the user's choices to these functions. `detach`, `restore` and `rejoin` do nothing if the app has its own player. Player bar and queue panel ask the store whether the queue is the app's own, and no longer look at `local`.
- **While `alone`,** rows of `playback.state` are ignored and no zone is shown as controlled. A row with a zone leads to `sync(false)`, not to `clear()`: the server's answer ends the player if it has to.
- **Changing the queue at the server:** starting and choosing begin with `hold` as today, adding, moving and removing only while `alone`. While alone `hold` first tries the return and succeeds only after it. Without an answer the interface asks whether the server can still be reached (`check`); if not, it enters the offline mode and carries out the same choice from the stored content. `sync(true)` is never answered from the device. So no old copy can play instead of, or overwrite, what was just started.
- `start(server, account, ticket)` accepts no ticket: at a start without a connection the account is that of the stored profile.
- Plays are written and sent by the native part. The interface's outbox holds favorites only; `unsent` adds the number of plays from the native part, so that changing the server names them.
- Settings: "Only over Wi-Fi" appears where the platform says that connections can be metered. "Prefer stored music" appears in every app that offers offline content. In the desktop app the store asks `fileUrl` without a key while it is on, and requests a stream address only if there is no file or it cannot be read. Texts that say "computer" get their variants for phones (`handheld`).
- **Until pull request 3** `offlineFiles` is null outside the proof build, so that nothing is offered by half. The app then offers offline content only to a server with the feature `offline-player` in `/health`.

**The bridge,** as `platform.ts` and the two plugins have it (fixed before pull request 3, so that both sides can be built at the same time):

| Plugin | Addition |
|---|---|
| `Player` | `start({server, account, ticket?})`: no ticket is one that is needed |
| | `startStored({tracks, start})`: replaces the queue and plays from the track ID `start`, or the first; resolves when the native part has taken it. `tracks`: `{trackId, recordingId, title, artist, album, durationMs, imageId \| null}` |
| | `insertStored({mode: 'next' \| 'append', tracks})`, `playStored({id})`, `removeStored({id})`: by entry ID; an entry that does not exist is ignored |
| | `storedQueue()` → `{revision, currentId \| null, entries: [{id, trackId, recordingId, title, artist, album, durationMs, imageId \| null, stored}]}` |
| | in the snapshot: `alone`, `needsTicket`, `unsentPlays`, `queueRevision` (raised whenever `storedQueue()` would answer something else but the current entry). Entries that are not stored are named by `storedQueue()` only, or every snapshot would carry a long list |
| | The four functions that change something reject with `connected` if the player is not alone: the interface then uses the server |
| `Offline` | `setPreferStored({account, prefer})`, `askNotifications()` → `{granted}` (asks at most once, resolves at once where nothing is to be asked), `stopped` in the state of the order |

IDs of entries made on the device are strings that no server gives (`local-…`); after the return `queueRevision` changes and the server's IDs are there.

### 6. Security

- Files lie in the app's private storage, readable for no other app. They are not encrypted a second time, as on the desktop.
- Downloads go only to the stored server, follow no redirects and never log an address, as `UpdateDownload` does.
- The file source of ExoPlayer opens only names from the folder, never a path from an answer.
- Both tickets end with the sign-in. A signed-out device that has had no contact can play its stored tracks until the next one, as a computer can.

### 7. Tests

- **Kotlin (JVM):** store, order, and above all core and queue source together against a fake server, engine and clock, with every answer lost once; shared tables with Rust and TypeScript.
- **Server:** API tests for the ticket (opens nothing else, and nothing else opens it), `stored`, the pages of the queue, the version after every kind of change, a play that arrives by both ways, and the return sent twice.
- **Emulator,** each with the renderer stopped: an album downloaded; the network lost in the middle of a mixed queue, ten tracks played alone, the network back: queue, history with times and no double play; the process killed meanwhile; a metered network (`cmd netpolicy`/`svc`) during a download; the ticket expired.
- Only by hand: a real train, and what manufacturers do to background jobs.

### Progressive loading

Lists stay subscriptions. The copy of the queue is read in pages by key and never holds up playback; the index is read as on the desktop.

## Risks / Trade-offs

- [A job does not run in a network without the internet, or ends when the app is swiped away] → found out first (task 2.1). If it fails at home without internet, the foreground service is used there too; if swiping ends it, the manual says so and the next start goes on.
- [Two parts decide whether there is a connection] → only the native one decides about the queue, and its decisions are visible in the snapshot.
- [Rules of the queue exist in TypeScript and Kotlin, rules of the files in Rust and Kotlin] → shared tables of cases.
- [A queue of 10,000 entries] → about 3 MB in memory and on the disk; positions are stored apart from the entries.
- [Android frees space] → it may clear caches, never `filesDir`; the user can delete everything in the system's settings, and the next sync notices.
- [Manufacturers stop downloads] → what is there stays, and the next start goes on.

## Migration Plan

One migration: `play_queues.version` (integer, default 0) and `user_device_settings.prefer_offline` (boolean, default true); `docs/architecture/data-model.puml` follows. All fields of the API are additions, and the path of the player's ticket stays. Servers and apps can be updated in any order: an older server does not name the feature, and the app then offers nothing; an older app does not use the new endpoints.

## Pull requests

1. **Server and the rules of the player:** endpoints, tickets, version of the queue; `StoredQueueSource` and the core with their unit tests, still without files, so that the endpoints are proven by what uses them before they are merged. An installed app behaves as before.
2. **Native store and downloads,** with the proof first. Not offered yet. Can be built beside 1.
3. **Joining both, interface, manual, archive.**
