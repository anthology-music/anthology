# Design

## Context

See proposal.md. Today:

- `client/src/services.ts` derives the WebSocket address from `location`; REST calls, media URLs and image grants are relative paths. `AuthSession` and `createApi` already take a `baseUrl`.
- The refresh token and the device ID lie in `localStorage` behind the synchronous `KeyValueStorage` (`client/src/platform/storage.ts`).
- The server uses bearer tokens and signed URLs, never cookies. It sends no CORS headers.
- `/api/v1/health` is public and names the server's version. The sync protocol has a version of its own; a mismatch closes the connection with 4426.

## Goals / Non-Goals

**Goals:** one interface for browser and app; a thin native layer; the shape that offline content, CD import and the mobile apps need later; packages that provably start on all three systems.

**Non-Goals:** see "Not part of this change" in the proposal.

## Decisions

### The app brings its own interface (ADR 0025)

The packaged client runs on the app's origin and talks to the server across origins.

- *Alternative: load the interface from the server.* Versions would always match and no CORS were needed, but nothing would start without a connection, which offline content needs, and pages of any entered address would reach native functions.
- *Alternative: send every request through Rust.* No CORS, but media, images, REST and WebSocket would need a second transport with its own streaming and TLS trust.

Origins: `tauri://localhost` (Linux, macOS) and `http://tauri.localhost` (Windows, `useHttpsScheme` stays `false`, otherwise WebView2 blocks servers reached over plain HTTP).

### CORS on the server

Starlette's `CORSMiddleware` in `server/anthology/api/` with exactly the two origins above as a constant (nothing to configure), the methods the API uses, the headers `Authorization` and `Content-Type`, `allow_credentials=False`, and a long `max_age`: every authorized request needs a preflight, which would cost a round trip of the 2 s budget each time. Streaming, range requests, WebSocket and the mounted web client are not touched: the middleware only edits the start of a response.

- What protects the server is that it uses no cookies: a foreign page has no sign-in to abuse. CORS only decides who may read answers; it does not reject simple requests. The WebSocket is not covered by CORS and needs no origin check, because `hello` carries the token.
- Unhandled errors (500) are answered outside the user middleware and would lack the header, so the app would call the server unreachable. They have to carry it too.
- Preflights of other origins now get 400; everything else of other origins is answered as today, without the header.
- `<audio>` and `<img>` need no CORS, the signed URLs stay as they are. The mobile apps add their origins later.

### Platform layer

`client/src/platform/` offers one interface, `Platform`, with a web implementation (today's behavior) and a desktop implementation; `platform()` chooses once at the start, before the boot file `auth` creates the services. Features never ask which platform runs; they ask for a function or a capability:

| Member | Web | Desktop |
|---|---|---|
| `serverBase()` | `''` | the stored address |
| `choosesServer` | `false` | `true` |
| `sessionStorage` | `localStorage` | credential store, see below |
| `describeDevice()` | browser and system, type `web` | computer name, type `desktop` |
| `saveUrl(url, name)`, `saveBlob(blob, name)` | anchor with `download` | save dialog; answers `saved`, `cancelled` or `failed` |
| `openExternal(url)` | new tab | system browser |
| `reload()` | – | loads the interface afresh |
| window and tray | – | see "Window and tray" |

`serverUrl(path)` turns the server's relative paths into addresses. Places: `services.ts` (WebSocket, and `baseUrl` of `AuthSession` and `createApi`), `playback/store.ts` (`element.src`), `covers/grant.ts` (also the full image that `CoverGallery` opens in the browser), `library/downloads.ts`. `PlaylistPage.vue` and `downloads.ts` give up their own anchors for `saveBlob` and `saveUrl`; `session.ts` takes `describeDevice` from the platform. Lint rules (`no-restricted-imports`, `no-restricted-globals`, `no-restricted-properties` for `globalThis.location`) keep `@tauri-apps/*` and `location` inside `platform/`.

The desktop implementation is loaded with a dynamic import only if the build says so (`ANTHOLOGY_TARGET=desktop`), so the web client contains no Tauri code. The desktop build uses hash routing and an output folder of its own (`dist/desktop`): the server image copies `dist/spa`. `tauri dev` uses the dev server with its existing proxy and an empty `serverBase()`, so the origin list needs no development entry.

### Server address

- Entered as host name or address, optionally with scheme and port. Path, query and credentials in the address are refused (a server below a path is not supported, as in the web client).
- Stored in the app's configuration folder (`server.json`) with the device ID, not in the credential store: both are no secrets, and the package check sets the address.
- HTTPS is the preferred way: `wss` and all media addresses follow the scheme of the stored address. A stored HTTPS address never falls back. The server itself keeps speaking HTTP behind a reverse proxy with TLS (`docs/install.md`).
- The Rust command `check_server` asks `GET /api/v1/health` with the app's `Origin` and explains the result. Without a scheme it tries HTTPS, then HTTP:

| Result | Outcome |
|---|---|
| HTTPS: certificate rejected | reported, ends the attempt, no HTTP |
| HTTPS: valid answer that is not Anthology's | "no Anthology server", no HTTP |
| HTTPS: refused, no answer, or the port speaks no TLS | HTTP is tried |
| Anthology's answer without `Access-Control-Allow-Origin` | the server is too old for the app (below 0.2.0) |
| 502, 503 or 504 (a reverse proxy whose server restarts) | "not reachable", try again; no HTTP |
| redirect | followed once, checked like an entered address, and the final origin is used; never from HTTPS to HTTP |

- The web engine then asks the same address; only its success counts, because the interface uses it. If Rust succeeds and the web engine does not, the app says that the system blocks the connection. Rust and the web engine may judge certificates differently.
- With HTTP the user confirms once per server that the connection is not encrypted; the server settings keep showing it.
- The same diagnosis runs when the stored server does not answer at the start, so that an expired certificate is not called "not reachable".

### Session: three results instead of two

Today `AuthSession.restore()` answers `false` for every failure, a rejected `fetch` escapes as a `TypeError`, the store tries only once, and the guard sends everything to the sign-in. New, for the web client too:

- `restore()` answers `signed-in`, `signed-out` or `unreachable`; network errors become `server_unreachable`. The store counts as restored only after a definite answer. A failed refresh is tried again with growing pauses.
- The guard shows the page "Server not reachable" with "Try again" (in the app also "Change server"); the stored sign-in stays.
- **Late answers:** `clear()` starts a new generation of the session; `refresh`, `login` and `setup` drop answers of an older one. Today a sign-out during a refresh can bring the old sign-in back.
- **Writes:** storage writes run in order, and the shared refresh ends only when the new token is stored, because a lost rotation signs the device out (users, Refresh token rotation).

### Changing the server

The services are singletons, and lists, signed URLs and timers of the old server live in several stores. The change therefore ends with a reload of the interface, in this order:

1. The new address is checked and confirmed. Until then cancelling changes nothing.
2. Player and sync connection stop.
3. The app signs out at the old server, with a refreshed token if needed, for at most three seconds.
4. The cache database is closed and deleted; its name contains the server, so a write on its way cannot reach the new server's lists. The web engine's own data (HTTP cache with covers and audio) is cleared as well; the chosen language stays.
5. Token and device ID (it belongs to one server) are removed, the new address is written.
6. The interface is loaded afresh.

### Credential store

Rust commands `secret_get/set/delete` on the `keyring-core` crate with the store crates for Secret Service, macOS Keychain and Windows Credential Manager. Rust forms the entry name from the configured server; the interface cannot name entries.

- The desktop storage reads its value once before the app mounts; `set` and `remove` return promises, and `AuthSession` waits as described above. Only the refresh token is a secret.
- No store available, or a write fails later (locked keychain): the old entry is deleted if possible, because presenting a replaced token would sign the device out; the token stays in memory. A locked store may refuse the deletion too, also when signing out: then `server.json` gets the mark "stored sign-in is invalid" (no secret), the app ignores the entry while it is set, and the next successful write clears it. Sign-in page and settings say that the sign-in ends with the app. Never a plain file.
- One instance only (`tauri-plugin-single-instance`): two would exchange the same refresh token and be signed out. A second start shows the window.

### Window and tray

- Closing: if the user wants sound from this computer, the window is hidden and playback goes on; otherwise the app quits. The player store exposes this intent (`wanted`): `playing` is false for a moment between two tracks. Paused counts as not playing; the position is stored. A zone that plays needs no app (playback, Server-side control of network outputs).
- If playback ends or is paused while the window is hidden, the app stays: it never disappears by itself.
- The tray icon exists while the app runs: show window, play/pause, next, quit. On Linux only the menu works, and some desktops show no tray icons at all; starting the app again always shows the window.
- Every way out (tray, closing without playback, Cmd+Q, end of the session) takes the same path: stop, report the position, wait for a pending token write. Rust ends the app after two seconds even if the interface does not answer.
- Hidden windows may be throttled, and the next track needs `ended`, REST, the state stream and `play()`. The window switches background throttling off; the WebDriver test on Linux and A6 prove that following entries play.
- Media keys: the client sets the Media Session API, which the three web engines pass to the system. Whether each does so in the app can only be seen by hand (A6). If one does not, `souvlaki` (MIT) is the way out, in a change of its own.

### Links and files

- `on_navigation` allows only the app's origin; `on_new_window` always denies. `http(s)` addresses open in the system browser (`tauri-plugin-opener`, called by Rust only; the interface needs no permission for it), all other schemes are dropped.
- Downloads: Rust command `save_url(path, name)`: save dialog, then a streamed request to the configured server into a temporary file next to the target, renamed when complete. It takes a path, never a full address; the path is resolved first (`..`, encoded forms) and must then lie below `/api/v1/`. Redirects are refused. It sends no token (the URLs are signed). The suggested name is reduced to a file name. `saveBlob` writes through `save_bytes` after the same dialog.
- The download notice, today only "untagged" and "failed", learns progress and success; a cancelled dialog shows nothing. The interface names each download, so that the progress of two at once cannot be mixed up.

### Security

- Capabilities: one window, local content only, no `remote` URLs, only these commands: `check_server`, `server_get/set`, `device_info`, `secret_get/set/delete`, `web_data_clear`, `save_url`, `save_bytes`, `tray_state`, hide, show and quit; and listening to the events for closing, tray and download progress. No shell, no general file access, asset protocol off.
- CSP: scripts only from the app; `connect-src`, `img-src`, `media-src` allow `http:`, `https:`, `ws:`, `wss:`, `blob:`, because the server's address is the user's choice, and `connect-src` Tauri's own `ipc:` and `http://ipc.localhost`. Quasar needs inline style attributes: Tauri's nonces must not switch them off for `style-src`.
- TLS: the system's trust store decides, in the web engine and in Rust (platform verifier). No option to ignore errors; the manual explains how to trust an own authority.

### Versions

The app asks `/health` each time the sync connection opens and compares versions. Below 1.0.0 the minor version counts, from then on the major one:

- same → nothing; "About" then shows no warning either (today it warns about every difference and advises a reload, which stays right for the web client only);
- different → a dismissible notice names both versions and which side is older, with a link to the releases;
- sync protocol refused (4426) → the existing "outdated" state. It also occurs when the app is newer than the server; the app's text follows from the two versions.

### Packages

| System | Package | Notes |
|---|---|---|
| Linux x86_64 | `.deb`, `.rpm` | built on `ubuntu-latest` in an `ubuntu:22.04` container for its older glibc; web engine, GStreamer plugins and tray library are declared as dependencies |
| Windows x86_64 | NSIS `.exe`, per user | no administrator needed |
| macOS | `.dmg`, universal | ad-hoc signature (`signingIdentity: "-"`), required on Apple Silicon |

No AppImage: it would have to bundle GStreamer with whatever plugins the build machine has, of unclear licenses (ADR 0004: no GPL code in the installer). `.rpm` dependencies are written as capabilities or alternatives that exist on Fedora and openSUSE, and both packages are installed in containers of these distributions in CI.

The version comes from `client/package.json`; `release.py check` also covers `Cargo.toml` and `Cargo.lock`. The desktop workflow is callable (`workflow_call`); on tags the jobs `publish` and `release` in `images.yml` need it, so a failed desktop build stops the release before any image is published. `release.py` assembles the packages and `SHA256SUMS`, which makes the list testable.

### Checks in CI

`tools/desktop-check/` (Python, standard library): a small server that answers `/api/v1/health` and `/api/v1/setup` like Anthology, with the server's CORS rule, and records requests. The check writes `server.json`, starts the built app and passes when the app asked for `/setup` from the expected origin. It runs twice, over HTTPS (with a test authority that the check adds to the runner's trust store) and over plain HTTP. This proves on every system that the package starts, the interface runs, and CORS and mixed content work, without a WebDriver (which macOS lacks).

- **First task of the client part** is this check with a bare shell, which only reads `server.json` and passes the address on as the base of the services. If a system blocks plain HTTP from the app's origin (App Transport Security on macOS needs `NSAllowsArbitraryLoadsInWebContent` in `Info.plist`; WebKitGTK, WebView2's local network rules and adding a test authority on the macOS runner are to be proven), the design is revisited before anything else is built.
- Linux: a WebDriver test (`client/e2e/desktop/`, a `.ts` file so that the traceability check reads it, not run by Playwright but by Vitest with a configuration of its own and `selenium-webdriver`, Apache-2.0, development only) with `tauri-driver`, a virtual display and an unlocked Secret Service against the real server: enter the address, sign in, play on with a hidden window, second start, restart and still be signed in.
- Rust tests and `tools/desktop-check` cannot name scenarios. What only they prove, or what needs a native dialog, is entered in the acceptance checklist as well (task 3.6).
- Pull requests: one build job with a matrix that the job `changes` computes: all three systems if `client/src-tauri/**`, `client/src/platform/**`, `tools/desktop-check/**` or the workflow changed, only Linux for other changes of the client. The matrix job always runs, because `checks-passed` accepts a skipped job only if nothing was to be checked. Pushes to `main` build all.
- Rust: `cargo fmt --check`, `clippy -D warnings`, `cargo test`.

### Progressive loading

Unchanged through database, server and protocol. The cache stays Dexie, which works in all three web engines and keeps one implementation; SQLite comes with offline content, where files and lists belong together. The cache is deleted when the server changes.

### New dependencies

Tauri 2 with `tauri-plugin-single-instance`, `-dialog`, `-opener` and `@tauri-apps/api` (MIT/Apache-2.0); `keyring-core` and its stores (MIT/Apache-2.0, to be confirmed by the license tool); `reqwest` with rustls and the platform's verifier (MIT/Apache-2.0). Some transitive crates of Tauri are MPL-2.0 (weak copyleft per file); ADR 0025 records that they may be used unchanged, as `certifi` already is on the server. The license tool reads `cargo metadata` into section 3 (`Cargo.lock` names no licenses), refuses copyleft and unknown licenses as before, and learns that `MIT OR LGPL-2.1` leaves a choice. The app shows its own license list, because the server's list does not cover it.

## Risks / Trade-offs

- [Web engines differ, above all WebKitGTK] → package check on all systems, WebDriver test on Linux, manual checks by hand (A6); systems nobody tried are named in the release's result.
- [Unsigned packages: Windows and macOS warn] → the manual shows how to start them anyway and how to compare the checksum.
- [No automatic updates: old apps] → version notice; the server stays compatible within a minor version.
- [Rust build times in CI] → cache, and three systems only when the native part changes.
- [A tray without support hides a playing app] → starting it again shows the window.

## Pull requests

One change, three pull requests; the change is archived with the last one.

1. **Proof:** CORS, shell, package check on three systems, workflow, licenses, ADR 0025.
2. **App:** session, platform layer, server, credential store, links, files, WebDriver test.
3. **Desktop behavior and release:** tray and closing, versions, packages, release, manual, checklist.

No release is tagged between the first and the third.

## Migration Plan

Servers get the CORS headers with the update; nothing to do for operators. Older servers cannot be used with the app, which says so. Rollback: remove the packages from the release.
