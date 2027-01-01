# Tasks

## 1. Pull request 1: server and rules of the player

- [x] 1.1 `StoredQueueSource` and the additions to the contract and to `PlayerCore` (decision 4) against a fake server, engine, store and clock; verify each rule with unit tests, above all: the connection lost while a stream is prepared, while the current one plays from its buffer and after its end; the stored copy of a starving track; 15 seconds; "previous" to an entry that was passed over; "next" during the wait; end of the queue; every answer lost once; a return during which the core moves on; the current track deleted; `hold` and `sync(true)` while alone, also with nothing held; the connection lost between the start of an album and its `sync`; the same entry after a restart (one play); `revoked` and `invalid_ticket`. Without stored files the requests are the same as before
- [x] 1.2 `play_queues.version` with its migration and the data model; verify the version for start, insert, move, remove, clear, takeover, hand-over from a zone, renumbering and deleted tracks in several queues, and that a skip or report does not raise it
- [x] 1.3 `player_session` per path and the reasons `revoked` and `invalid_ticket`; verify that a ticket opens only its own endpoints and nothing else opens them, after signing out, blocking, expiry and two rotations of the key
- [x] 1.4 `progress`: `track_id`, `file_key`, `queue_version` in the answer, `stored` and `play_id` in the request; verify that an equal key starts no transcode and another one does, and that a play counted by the server and sent by the app stands in the history once, in both orders
- [x] 1.5 `GET /playback/player/queue` from any entry on; verify with 10,000 entries and with a change between two pages, which `queue_version` shows
- [x] 1.6 `POST /playback/player/return`; verify: sent twice, entry gone, current track deleted, zone chosen, wrong clock, 500 plays, one invalid play, and side by side with `progress`, `select_output` and a skip on PostgreSQL
- [x] 1.7 Setting `prefer_offline` per user and device with its migration; verify the default and two devices
- [x] 1.8 `POST /offline/ticket` and `/offline/downloads`, also without tracks; API types; `server/AGENTS.md`

## 2. Pull request 2: files and downloads

- [x] 2.1 **Proof first**, in the emulator on API 37.2 and 35, and on the oldest image that starts: a job in a network without the internet, through a VPN, with the app swiped away, with the permission for notifications refused, with a network that becomes metered and back, with the process ended; tell the maintainer the result and correct decision 3 if needed
- [x] 2.2 File store in Kotlin with lists, outboxes, free space and the shared table of cases, which the Rust tests read too; verify with unit tests, also for a full disk and an interrupted rename
- [x] 2.3 Order, job and service with notification; verify with unit tests against a local HTTP server: every answer of the table, being prepared, another key than planned, refused ticket, replaced and empty order, order made while hidden, "Stop", a file that fails for good (no second order by itself), connections bound to the given network, a network that stops to suit, an unfinished order at the next start
- [x] 2.4 `offlineFiles` of the Android platform (only in the proof build for now), covers below `/_offline/`, `order` in `runSync`; verify with Vitest that the desktop's way is unchanged, that an aborted run cancels no order, that nothing an order needs is removed, and that no other name or path is answered
- [x] 2.5 Emulator: an album downloaded with the renderer stopped, interrupted and resumed, over HTTP and HTTPS; licenses, lint, `client/AGENTS.md`

## 3. Pull request 3: joining, interface, manual

- [ ] 3.1 Source, store and engine joined: file addresses, unreadable files, covers on the lock screen, files that are played are kept, network callbacks; verify with unit tests and in the emulator
- [ ] 3.2 Queue without a connection with the shared table of `localQueue.ts`; stored per account; verify a restart, two accounts and a changed server
- [ ] 3.3 `AppPlayer` additions, the store, `remoteControl`, player bar and queue panel in the offline mode, `unsent`, start without a ticket; verify with Vitest per scenario, also a zone controlled before the loss, and "play" pressed before the loss was noticed
- [ ] 3.4 Offline content offered on Android and the feature in `/health`: action, page, settings with "Only over Wi-Fi", question for notifications, texts for phones, layout at phone width; verify with Vitest and against the mockups
- [ ] 3.5 "Prefer stored music" in the settings of both apps and its effect in the desktop app; verify with Vitest: on, off, file that cannot be read, no stream address requested for a stored track
- [ ] 3.6 Emulator cases of decision 7; the metered, "Stop" and "Screen off during a download" scenarios of the downloads; a saved change of "Only over Wi-Fi" reaches the waiting order at once; remove the probe of task 2.1 (`app/src/proof`)
- [ ] 3.7 Manual in both languages (offline, Android app, settings), walkthrough, `CHANGELOG.md`, roadmap, agent notes, ADR 0029 (downloads and the queue without the interface), checklist A7
- [ ] 3.8 `traceability update` and `check`, `openspec validate --all --strict`, all linters and tests
