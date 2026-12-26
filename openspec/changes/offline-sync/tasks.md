# Tasks

## 1. Native file store and file service (pull request "native")

- [ ] 1.1 Build the file service and prove in `tools/desktop-check` that the installed app plays and seeks in a FLAC, an MP3 and an M4A file and shows a cover from it on Linux, Windows and macOS, also with a proxy configured in the system; stop and revise the design if one of them fails. Handle a proxy without an exception for the loopback address (design, decision 7); the proof on Linux shows, with a server reachable only through the proxy, that `/health` and a WebSocket arrive there and audio and cover do not, for the environment and for GNOME, right after the address is handed out. Write ADR 0027
- [x] 1.2 Test the service in Rust: ranges, wrong secret, wrong host, other methods, names outside the pattern, bound to the loopback address only; and the decision on the proxy as a pure function: mixed lists, error, timeout, SOCKS, unchanged result
- [x] 1.3 Build the file store with its commands: resuming with entity tag, completeness, free space, cancelling, the proxy of the system for downloads on Linux, lists of keys per account, removing, outbox file, clearing at a change of the server and at the next start; verify with Rust tests against a local server, including the answers 200, 206 and 416, a broken connection, an answer without a length, a full disk (settable minimum of free space) and the files of a second account
- [x] 1.4 Update `THIRD_PARTY_LICENSES.md` and `client/AGENTS.md` (which expects SQLite for offline content)
- [x] 1.5 Add the ability `offlineFiles` to `client/src/platform/` (absent in the web client); verify with unit tests and that the web build contains none of it

## 2. Server (pull request "server")

- [x] 2.1 Migration 0034, models and the updated `docs/architecture/data-model.puml` (`OfflineSelection` becomes `OfflineMark`, `OfflineCopy` is removed, `FavoriteState` is new); verify the migration on SQLite and PostgreSQL
- [x] 2.2 Move the delivery of a track (decision, address, file key) into `playback/delivery.py`, use it in the route and in the zone player, and return the key from `/playback/urls`; verify with the existing tests plus the key
- [x] 2.3 Module `offline`: marks, their stream, their tracks and preparing files; verify with tests per scenario, including access to playlists, deleted targets, the refused web client, the offline bitrate, a change between two pages, `known` after a replaced original, another quality, other formats and a corrected title, two devices of one account, and with 10,000 entries without `OFFSET`; name the feature in `/health`
- [x] 2.4 Low priority for transcodes of offline use; verify with tests for a listener next to a full background queue, for a listener who wants a waiting transcode, and with two `Transcoder` instances; say in `docs/install.md` that one slot leaves no room for listeners
- [x] 2.5 Queue takeover in `playback`; verify with tests for order, repeated tracks, missing tracks, position, the counted play and a controlled zone
- [x] 2.6 Plays and favorite changes with their time in `personal_data`; verify with tests for repeated requests, a play already counted by the queue, wrong clocks, deleted tracks, and favorite changes that arrive out of order or after the retention of the change log
- [x] 2.7 Generate the API types; update `docs/architecture/sync-protocol.md`, `docs/architecture/search-syntax.md` (which promises the full syntax offline) and `server/AGENTS.md`

## 3. Client (pull request "client", after 1 and 2)

- [x] 3.1 Index and sync: runs, renewal, limit, free space, several accounts; verify with unit tests using a fake server and fake files, and that the first rows of an offline list of 10,000 tracks appear within 300 ms
- [x] 3.2 Connection state, guard, navigation and notice; verify with unit tests for start and loss, addresses without an answer, foreign answers, the refresh of the proxy before a probe, and that a refusing server does not lead there
- [x] 3.3 Player with two kinds of queue, own files while connected, loss and return; verify with unit tests with the fake audio for the orders of events at the return: old state before the takeover, state before its answer, late old state, a skip, the end of a track or the counting threshold during the request, a local skip in an outage too short for the offline mode, a controlled zone, a deleted current track, a session that returns after a start without a connection
- [x] 3.4 Outbox for plays and favorites; verify with unit tests, including a change of the account
- [ ] 3.5 Interface: action on albums and playlists, page "Offline" with states and search, settings (quality, limit, used space, removing), warnings when changing the server (form and link) and when signing out without a connection; verify with component tests
- [ ] 3.6 Extend the WebDriver test of the desktop app: mark an album, stop the server, restart the app, play the album, start the server, see the play in the history and the queue on the server. With a proxy that can break off, name the scenarios whose logic is native there: a broken download goes on, a changed file starts again, a closed app goes on, a nearly full disk stops
- [ ] 3.7 Manual in both languages, walkthrough, `docs/roadmap.md`, `docs/acceptance/checklist.md` (A6), `docs/agent-notes.md`, CHANGELOG

## Workflow follow-up

- Archive the change with the last pull request and verify `openspec validate --all --strict` and the traceability check.
