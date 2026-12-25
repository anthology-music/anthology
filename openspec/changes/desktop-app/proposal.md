# Proposal

## Why

Anthology only runs in the browser. Offline content, CD import and playback that survives a closed browser tab need an installed app (ADR 0002, milestone 3), but `client/src-tauri/` is empty, the client only knows the server it was loaded from, and the server refuses requests of any other origin. The maintainer decided the order: **the desktop app first, then offline content in it, then the mobile apps; no offline content in the browser.**

## What Changes

- An installable desktop app (Tauri 2) for Linux, Windows and macOS with the existing interface. It brings its own copy of the client and connects to the server whose address the user enters.
- The server accepts requests from the origins of the Anthology apps (CORS), and from no other origin.
- The app talks to the server over HTTPS (with the certificates the system trusts) and prefers it; plain HTTP in the home network stays possible after a confirmation.
- The sign-in is kept in the operating system's credential store.
- Music plays on when the window is closed; the app is then reachable through its tray icon or by starting it again.
- Links open in the browser, downloads ask where to save.
- The web client also gains a page "Server not reachable" that keeps the sign-in, instead of sending the user to the sign-in form.
- The app names a server of another version instead of failing in odd places.
- CI builds the packages and starts each one against a small test server; a release offers them unsigned, with checksums and without automatic updates (decided with the maintainer).
- The open change `offline-sync` loses the browser: it follows in the desktop app after this change.

Not part of this change: offline content, CD import, import of folders of the PC, automatic updates, signing with paid certificates, starting with the system, finding servers in the network, several servers side by side, mobile apps.

## Capabilities

### New Capabilities

- `client-apps`: what the installed apps do beyond the web client: connection to a server, credential storage, window and tray, links and files, versions and packages.

### Modified Capabilities

- `users`: requests from the origins of the apps are accepted ("Origins of the apps" is added); clients tell "server not reachable" and "signed out" apart ("Server not reachable" is added, also for the web client).

## Impact

- **Domains:** client-apps (new, client only), users. `playback` stays unchanged: its media keys also apply to the app.
- **Server:** CORS for a fixed list of origins in `server/anthology/api/`. No data model change, no migration: the device type `desktop` exists.
- **Client:** `client/src/platform/` becomes the only place that knows the platform; new feature `client/src/features/client-apps/`; Rust shell in `client/src-tauri/`.
- **CI:** workflow `desktop` with the gate job `desktop checks` (the maintainer adds it to the required checks); the release workflow attaches the packages.
- **Dependencies:** Tauri 2 and its crates (MIT/Apache-2.0; some transitive crates MPL-2.0, used unchanged), listed by the license tool. Nothing GPL, no bundled media framework.
- **Docs:** ADR 0025, domain list, manual in both languages, release checklist, acceptance checklist, roadmap.
- **Non-functional requirements (2 s, 500,000 tracks):** the interface is on the computer and needs no download at the start; lists use the same protocol, windows and cache as in the browser.
