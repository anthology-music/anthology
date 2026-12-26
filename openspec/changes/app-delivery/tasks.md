# Tasks

## 1. Pull request 1: proof and signing

- [x] 1.1 Update archive for macOS in the build; list `packages.json` with package IDs and purpose in `release.py`; verify in `server/tests/test_release_tool.py`
- [x] 1.2 Script for signing, job `sign` in `images.yml` on tags with its final check, condition of `publish`, public key and `requireSignedVersion` with their comparison in `release.py check`; verify that a missing key fails on a tag, that `main` still publishes, and that no build job sees the secret
- [x] 1.3 Native side: updater, URL scheme, reading the link, check of the download address; verify with `cargo test` for malformed links, a foreign address and that nothing is logged
- [ ] 1.4 Proof in the workflow `desktop` with the feature `proof` and the extended `tools/desktop-check`: an installed app replaces itself with a signed newer one on Windows and macOS, starts and still reads its stored sign-in (on macOS after the system's question, which CI cannot answer: there the entry is still in place), also from a server with an authority of its own; it refuses a wrong signature, an older package under a newer number and a signature without a version; the link opens the installed app on all three systems. **Stop and revisit the design if a system blocks it**
- [x] 1.5 `docs/releasing.md`, "Once per repository": create and back up the key, environment with tag rule, secrets; ADR 0026 on signing and delivery through the server; licenses of the new crates; agent notes

## 2. Pull request 2: server and web client

- [ ] 2.1 Module `client_apps` with verification of list and files; verify against fixtures signed by Tauri's CLI and a signer in Python: valid, wrong key, old algorithm, changed file or comment, wrong size, other version, unsafe file name
- [ ] 2.2 Table `app_packages` with migration, job `client_apps.fetch`, both folders and their clean-up, settings; verify against a fake release server: success, broken connection, missing release, redirect to a foreign host, too large, no space, switched off, files by hand untouched, two requests at once (PostgreSQL), paused and cancelled job, emptied cache, job of an older version, pause after a failure, no request without a user's action
- [ ] 2.3 Release version for `/health`, API with signed downloads and the update answer (204, 409, address below the given origin), `pnpm api-types`, `docs/architecture/data-model.puml`; verify with API tests, also without a sign-in and for `edge` and candidates
- [ ] 2.4 `ANTHOLOGY_TLS_CA_FILE`; verify with tests for an authority, every form of private key, several certificates, no authority, an expired one
- [ ] 2.5 Page "Apps"; verify with Vitest per system (also Android, iPhone, iPad and unknown) and state, and with an end-to-end test over a fake release server injected into the app factory; correct the comment on listeners in `JobsView.vue`
- [ ] 2.6 Mounts in `deploy/` (Compose and Quadlet) and `docs/install.md`; manual in both languages (getting the app, folder by hand, certificate per system, Let's Encrypt), walkthrough, `CHANGELOG.md`, domain table and `openspec/config.yaml` (`client_apps`), agent notes

## 3. Pull request 3: app

- [ ] 3.1 Table `sign_in_codes` with migration, endpoints, audit log, deletion in `_revoke`; verify, also for a code created during a sign-out, with API tests per scenario, also for sign-out and a new sign-in in between and for two redemptions at once on PostgreSQL
- [ ] 3.2 Confirmation and order of the change in the app, "Connect app" in the web client; verify with Vitest that nothing is contacted before the confirmation, for a new, a connected and a signed-in app, an expired code, a redirect and a computer without a credential store; WebDriver test for "New app"
- [ ] 3.3 Updates with one notice, on macOS with the announcement of the system's question, progress, download as the other way, end of playback; verify with Vitest per scenario, also after a refused protocol, for a server without a release and for an app outside the applications folder
- [ ] 3.4 Manual, acceptance checklist (update and link per system, on macOS allowing and refusing the system's question, macOS app started from the `.dmg`; "Only by hand" with a reason for "Server was updated", "Update that is not signed by the project" and "Older package under a newer version number", which CI and Rust tests prove), roadmap, `CHANGELOG.md`, agent notes
- [ ] 3.5 `traceability update` and `check`, `openspec validate --all --strict`, all linters and tests; archive after `desktop-app`
