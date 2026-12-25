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

`CORSMiddleware` on the whole app with exactly the two origins above as a constant (`core/config.py` is not touched: nothing to configure), methods and headers the API uses, `allow_credentials=False`, `Content-Disposition` exposed. No website can have these origins, and because no cookie exists a foreign page gains nothing. Requests without `Origin` and of other origins behave as today. The mobile apps add their origins later.

Media: `<audio>` and `<img>` need no CORS. The signed URLs stay as they are.

### Platform layer

`client/src/platform/` offers one interface, `Platform`, with a web implementation (today's behavior) and a desktop implementation; `platform()` chooses once at the start. Features never ask which platform runs; they ask for a function or a capability:

| Member | Web | Desktop |
|---|---|---|
| `serverBase()` | `''` | the stored address |
| `choosesServer` | `false` | `true` |
| `sessionStorage` | `localStorage` | credential store, see below |
| `describeDevice()` | browser and system, type `web` | computer name, type `desktop` |
| `saveUrl(url, name)`, `saveBlob(blob, name)` | anchor with `download` | save dialog |
| `keepOpen(active)` | – | closing hides or quits |

`serverUrl(path)` in `platform/` turns the server's relative paths into addresses. It is used at the few places that hand a path to the web engine: player, image grant, downloads, WebSocket. An ESLint rule (`no-restricted-imports`, `no-restricted-globals`) keeps `@tauri-apps/*` and `location` inside `platform/`.

The desktop implementation is loaded with a dynamic import only if the build says so (`ANTHOLOGY_TARGET=desktop` at build time), so the web client contains no Tauri code. The desktop build uses hash routing: a reload must not depend on the app's file protocol.

### Server address

- Entered as host name or address, optionally with scheme and port. Path, query and credentials in the address are refused. Without a scheme the app tries `https`, then `http`. An answer counts only if `GET /api/v1/health` returns `status: ok` and a version.
- Stored in the app's configuration folder (`server.json`), not in the credential store: it is no secret, and the package check sets it.
- HTTPS is the preferred way: `wss` and all media addresses follow the scheme of the stored address. HTTP is tried only if nothing answers over HTTPS; a certificate error is reported (`check_server` tells it apart) and ends the attempt. A stored HTTPS address never falls back. The server itself keeps speaking HTTP behind a reverse proxy with TLS (`docs/install.md`).
- With `http`, the page says that the connection is not encrypted and offers to go on: this is the usual case in a home network.
- A refused CORS request and an unreachable server look the same in the web engine. Rust therefore repeats the failed check without CORS (`check_server`), to tell "not reachable", "no Anthology server" and "Anthology server without support for the app (older than 0.2.0)" apart.
- Changing the server signs out at the old one (best effort), then forgets token, device ID and the cached lists. The device ID belongs to one server.
- The start: no address → server page; address but no answer → the page "Server not reachable" with "Try again" and "Change server", the sign-in stays stored; else as in the browser. `AuthSession.restore()` tells "signed out" and "unreachable" apart for this. The web client uses the same page without "Change server".

### Credential store

Rust commands `secret_get/set/delete` on the `keyring-core` crate with the store crates for Secret Service, macOS Keychain and Windows Credential Manager. The entry name contains the server address.

- `KeyValueStorage` stays synchronous for reads: the desktop storage reads its values once before the app mounts, and writes through. `set` may return a promise; `AuthSession` waits for it before it announces the new token, because a lost rotation signs the device out (users, Refresh token rotation).
- Only the refresh token is a secret. The device ID lies next to the address.
- No store available (for example Linux without a Secret Service): the token stays in memory, and the settings and the sign-in page say that the sign-in ends with the app. Never a plain file.
- One instance only (`tauri-plugin-single-instance`): two would exchange the same refresh token and be signed out. A second start shows the window.

### Window and tray

- Closing: if audio plays on this computer, the window is hidden and playback goes on; otherwise the app quits. A zone that plays needs no app (playback, Server-side control of network outputs). The decision is made in the client (`onCloseRequested`), so it is tested with the player store.
- The tray icon exists while the app runs: show window, play/pause, next, quit. On Linux only the menu works, clicks on the icon send no event, and some desktops show no tray icons at all; starting the app again always shows the window.
- "Quit" stops playback, reports the position and waits at most two seconds for a pending token write.
- macOS: closing hides or quits by the same rule; the dock icon brings the window back.
- Media keys: the client sets the Media Session API, which the three web engines pass to the system. Whether each does so in the app can only be seen by hand (checklist A6). If one does not, `souvlaki` (MIT) is the way out, in a change of its own.

### Links and files

- `on_navigation` allows only the app's origin; `on_new_window` always denies. `http(s)` addresses open in the system browser (`tauri-plugin-opener`), all other schemes are dropped.
- Downloads: Rust command `save_url(path, name)`: save dialog, then a streamed request to the configured server into a temporary file next to the target, renamed when complete. It takes a path below `/api/v1/`, never a full address, follows no redirect to another host and sends no token (the URLs are signed). The suggested name is reduced to a file name. `saveBlob` writes through `save_bytes` after the same dialog.
- The client shows progress and a failure in the existing download notice.

### Security

- Capabilities: one window, local content only, no `remote` URLs, only the commands named here. No shell, no general file access, asset protocol off.
- CSP: scripts and styles only from the app (Quasar needs inline style attributes); `connect-src`, `img-src`, `media-src` allow `http:`, `https:`, `ws:`, `wss:`, `blob:`, because the server's address is the user's choice.
- TLS: the system's trust store decides, in the web engine and in Rust alike. No option to ignore errors; the manual explains how to trust an own authority.

### Versions

The app compares its version with `/health` at every connection. Below 1.0.0 the minor version counts, from then on the major one:

- same → nothing;
- different → a dismissible notice names both versions and which side is older, with a link to the releases;
- sync protocol refused (4426) → the existing "outdated" state, now with that link.

The web client cannot differ for long (it comes from the server), so it keeps its hint in "About".

### Packages

| System | Package | Notes |
|---|---|---|
| Linux x86_64 | `.deb`, `.rpm` | built on Ubuntu 22.04 for its older glibc; web engine, GStreamer plugins and tray library are declared as dependencies |
| Windows x86_64 | NSIS `.exe`, per user | no administrator needed |
| macOS | `.dmg`, universal | ad-hoc signature (`signingIdentity: "-"`), required on Apple Silicon |

No AppImage: it would have to bundle GStreamer with whatever plugins the build machine has, of unclear licenses (ADR 0004: no GPL code in the installer). `.rpm` dependencies are written as capabilities or alternatives that exist on Fedora and openSUSE, and both packages are installed in containers of these distributions in CI.

The version comes from `client/package.json`; `release.py check` also covers `Cargo.toml`.

### Checks in CI

`tools/desktop-check/` (Python, standard library): a small server that answers `/api/v1/health` and `/api/v1/setup` like Anthology, with the server's CORS rule, and records requests. The check writes `server.json`, starts the built app and passes when the app asked for `/setup` from the expected origin. It runs twice, over HTTPS (with a test authority that the check adds to the runner's trust store) and over plain HTTP. This proves on every system that the package starts, the interface runs, and CORS and mixed content work, without a WebDriver (which macOS lacks).

- **First task of the client part** is this check with a bare shell. If a system blocks plain HTTP from the app's origin (App Transport Security on macOS needs `NSAllowsArbitraryLoadsInWebContent` in `Info.plist`; WebKitGTK and WebView2's local network rules are to be proven), the design is revisited before anything else is built.
- Linux: a WebDriver test with `tauri-driver` against the real server: enter the address, sign in, play a track, restart and still be signed in.
- Pull requests: all three systems if `client/src-tauri/**`, `client/src/platform/**` or the workflow changed; otherwise only Linux for changes of the client. Pushes to `main` build all.
- Rust: `cargo fmt --check`, `clippy -D warnings`, `cargo test`.

### Progressive loading

Unchanged through database, server and protocol. The cache stays Dexie, which works in all three web engines and keeps one implementation; SQLite comes with offline content, where files and lists belong together. The cache is emptied when the server changes.

### New dependencies

Tauri 2 with `tauri-plugin-single-instance`, `-dialog`, `-opener` and `@tauri-apps/api` (MIT/Apache-2.0); `keyring-core` and its stores (MIT/Apache-2.0, to be confirmed by the license tool); `reqwest` with rustls and the platform's verifier (MIT/Apache-2.0). Some transitive crates of Tauri are MPL-2.0: used unchanged, which ADR 0004 already accepts for `certifi`. The license tool reads `Cargo.lock` into section 3 and refuses copyleft and unknown licenses as before. The app shows its own license list, because the server's list does not cover it.

## Risks / Trade-offs

- [Web engines differ, above all WebKitGTK] → package check on all systems, WebDriver test on Linux, manual checks by hand (A6); systems nobody tried are named in the release's result.
- [Unsigned packages: Windows and macOS warn] → the manual shows how to start them anyway and how to compare the checksum.
- [No automatic updates: old apps] → version notice; the server stays compatible within a minor version.
- [Rust build times in CI] → cache, and three systems only when the native part changes.
- [A tray without support hides a playing app] → starting it again shows the window.

## Migration Plan

Servers get the CORS headers with the update; nothing to do for operators. Older servers cannot be used with the app, which says so. Rollback: remove the packages from the release.
