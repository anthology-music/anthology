# Tasks

## 1. Pull request 1: proof

- [x] 1.1 CORS for the fixed origins of the apps; verify with API tests for preflight, sign-in, an authorized request, an unhandled error, a foreign origin, a request without origin and a range request
- [x] 1.2 Tauri project in `client/src-tauri/` with capabilities, CSP and icons from `docs/design/`; the desktop build of the client (`ANTHOLOGY_TARGET=desktop`, hash routing, `dist/desktop`); `server_get` and a small `platform/` with `serverBase()`, loaded before the boot file `auth` and used as `baseUrl` of `AuthSession` and `createApi`; verify that the web build contains no Tauri code and that Quasar's inline styles work under the CSP
- [ ] 1.3 `tools/desktop-check/` and the callable workflow `desktop` with computed matrix and the gate job `desktop checks`; verify that it passes on Linux, Windows and macOS over HTTPS and over plain HTTP, and that it fails for an app whose origin the server does not allow. **Stop and revisit the design if a system blocks it**
- [x] 1.4 License tool for the crates (`cargo metadata`, choice with `OR`), section 3 and MPL-2.0 in `THIRD_PARTY_LICENSES.md`, workflow `licenses`, Dependabot for cargo; verify in `server/tests/test_license_tool.py`
- [x] 1.5 ADR 0025 (amends ADR 0007), domain lists (`AGENTS.md`: client only; `openspec/config.yaml`), `client/AGENTS.md`, `docs/testing.md` (required check)

## 2. Pull request 2: app

- [ ] 2.1 Session: three results, retry, generations, ordered writes, the page "Server not reachable" for the web client too; verify with Vitest for a rejected request, sign-out during a refresh, a removal after a pending write and several refreshes at once; manual pages on signing in (both languages) and `CHANGELOG.md`
- [ ] 2.2 `Platform` with the web implementation, `serverUrl` at all places named in the design, lint rules; verify with the existing tests and a test per place with a server base
- [ ] 2.3 Rust commands for credential store, configuration, device and server check, single instance; verify with `cargo test`: mock store, every row of the table in the design, trusted, untrusted and missing certificate
- [ ] 2.4 Desktop session storage with a missing and a later failing credential store; verify with Vitest, also when the deletion fails, at the renewal and at signing out
- [ ] 2.5 Server page, server settings, change of the server in the order of the design; verify with Vitest per scenario, with a real cache database and a write on its way
- [ ] 2.6 Saving files with progress, success, cancel and failure; verify with `cargo test` against a local server (success, broken connection, redirect, refused path with `..` and encoded forms, unsafe name) and Vitest for the notice
- [ ] 2.7 Links and navigation; verify with `cargo test` for the rule and Vitest for the links
- [ ] 2.8 WebDriver test on Linux against the real server: address, sign-in, playback, restart

## 3. Pull request 3: desktop behavior and release

- [ ] 3.1 Closing, tray and quitting on one path; verify with Vitest with the player store, and in the WebDriver test that following entries play with a hidden window and that a second start shows it
- [ ] 3.2 Version notice, text for a refused protocol, "About" and license list of the app; verify with Vitest for an older and a newer app
- [ ] 3.3 `.deb`, `.rpm`, NSIS and universal `.dmg`; verify that the Linux packages install in containers of Debian, Ubuntu, Fedora and openSUSE, and run `tools/desktop-check` against every installed package (NSIS silently, the app from the mounted `.dmg`)
- [ ] 3.4 Release with packages and checksums assembled by `release.py`, version check with `Cargo.toml` and `Cargo.lock`, `docs/releasing.md`; verify in `server/tests/test_release_tool.py`, also that the workflow uploads every file
- [ ] 3.5 Manual in both languages: installing per system with the warnings of unsigned packages, checksums, server address, own certificates, tray (without screenshots of the app: the walkthrough runs in a browser); roadmap, agent notes, `CHANGELOG.md`
- [ ] 3.6 Entry A6 in `docs/acceptance/checklist.md` per system: install, media keys, tray and quitting, audio formats, credential store, HTTPS; "Only by hand" with a reason for "Album as zip", "Connection lost during a download" and "Quitting from the tray"
- [ ] 3.7 `traceability update` and `check`, `openspec validate --all --strict`, all linters and tests
