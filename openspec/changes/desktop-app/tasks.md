# Tasks

## 1. Server

- [ ] 1.1 CORS for the fixed origins of the apps; verify with API tests for preflight, sign-in, an authorized request, an exposed file name, a foreign origin and a request without origin

## 2. Shell and proof

- [ ] 2.1 Tauri project in `client/src-tauri/` with capabilities, CSP and icons from `docs/design/`; the desktop build of the client (`ANTHOLOGY_TARGET=desktop`, hash routing); verify that the web build contains no Tauri code
- [ ] 2.2 `tools/desktop-check/` and the workflow `desktop` with builds and the check on Linux, Windows and macOS and the gate job `desktop checks`; verify that it passes on all three over HTTPS and over plain HTTP, and that it fails for an app whose origin the server does not allow. **Stop and revisit the design if a system blocks it**

## 3. Platform layer

- [ ] 3.1 `Platform` with the web implementation, `serverUrl` at all places that use the server's paths, lint rules; verify with the existing tests and a test per place with a server base
- [ ] 3.2 Rust commands for the credential store, the configuration and the server check, single instance; verify with `cargo test` against the stores' mock, and the server check against a trusted, an untrusted and a missing certificate
- [ ] 3.3 Desktop session storage that is written before a new token is used, and the case without a credential store; verify with Vitest
- [ ] 3.4 Saving files (Rust streaming, dialog, temporary file, only paths of the configured server); verify with `cargo test` against a local server: success, broken connection, redirect to another host, refused path, unsafe name
- [ ] 3.5 Links and navigation; verify with `cargo test` for the rule and Vitest for the links

## 4. Interface

- [ ] 4.1 Server page, "Server not reachable", change of the server with removal of sign-in and cache, texts in both languages; verify with Vitest per scenario
- [ ] 4.2 Closing, tray and quitting; verify with Vitest with the player store
- [ ] 4.3 Version notice, server section and license list of the app in the settings; verify with Vitest
- [ ] 4.4 WebDriver test on Linux against the real server: address, sign-in, playback, restart

## 5. Packages and release

- [ ] 5.1 `.deb`, `.rpm`, NSIS and universal `.dmg`; verify that the Linux packages install in containers of Debian, Ubuntu, Fedora and openSUSE
- [ ] 5.2 License tool for `Cargo.lock` (section 3 of `THIRD_PARTY_LICENSES.md`, texts in the app) and its workflow paths; Dependabot for cargo
- [ ] 5.3 Release workflow with packages and checksums, version check with `Cargo.toml`, `docs/releasing.md`; verify with the tests of `release.py`

## 6. Documentation

- [ ] 6.1 ADR 0025, domain lists (`AGENTS.md`, `openspec/config.yaml`), `client/AGENTS.md`, `docs/testing.md` (required check), roadmap, agent notes, `CHANGELOG.md`
- [ ] 6.2 Manual in both languages: installing the app per system with the warnings of unsigned packages, checksums, server address, own certificates, tray
- [ ] 6.3 Entry A6 in `docs/acceptance/checklist.md`: install, media keys, tray, audio formats and credential store per system

## 7. Completion

- [ ] 7.1 `traceability update` and `check`, `openspec validate --all --strict`, all linters and tests
