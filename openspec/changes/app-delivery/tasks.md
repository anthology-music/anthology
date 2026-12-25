# Tasks

## 1. Pull request 1: proof and signing

- [ ] 1.1 Update archive for macOS in the build; list `packages.json` with package IDs and purpose in `release.py`; verify in `server/tests/test_release_tool.py`
- [ ] 1.2 Job `sign` in `images.yml` (environment `release` on tags, a key made at run time otherwise), signatures with the version, public key and `requireSignedVersion` with their comparison in `release.py check`; verify that a build without a key fails on a tag and that no build job sees the secret
- [ ] 1.3 Proof in the workflow `desktop`: an installed app replaces itself with a signed newer one on Windows and macOS, starts and still reads its stored sign-in, also from a server with an authority of its own; it refuses a wrong signature, an older package under a newer number and a signature without a version; the link opens the installed app on all three systems. **Stop and revisit the design if a system blocks it**
- [ ] 1.4 `docs/releasing.md`, "Once per repository": create and back up the key, environment with tag rule, secrets; ADR 0026 on signing and delivery through the server; licenses of the new crates; agent notes

## 2. Pull request 2: server and web client

- [ ] 2.1 Module `client_apps` with verification of list and files; verify against signatures made by Tauri's signer: valid, wrong key, old algorithm, changed file or comment, wrong size, other version, unsafe file name
- [ ] 2.2 Table `app_packages` with migration, job `client_apps.fetch`, both folders and their clean-up, settings; verify against a fake release server: success, broken connection, missing release, redirect to a foreign host, too large, no space, switched off, files by hand untouched, two requests at once (PostgreSQL), paused and cancelled job, job of an older version, pause after a failure, no request without a user's action
- [ ] 2.3 API with signed downloads and the update answer (204, 409, address below the given origin), `pnpm api-types`, `docs/architecture/data-model.puml`; verify with API tests, also without a sign-in and for `edge` and candidates
- [ ] 2.4 `ANTHOLOGY_TLS_CA_FILE`; verify with tests for an authority, every form of private key, several certificates, no authority, an expired one
- [ ] 2.5 Page "Apps"; verify with Vitest per system (also iPad and unknown) and state, and with an end-to-end test over a fake release server injected into the app factory; correct the comment on listeners in `JobsView.vue`
- [ ] 2.6 Mounts in `deploy/` (Compose and Quadlet) and `docs/install.md`; manual in both languages (getting the app, folder by hand, certificate per system, Let's Encrypt), walkthrough, `CHANGELOG.md`, domain table and `openspec/config.yaml` (`client_apps`), agent notes

## 3. Pull request 3: app

- [ ] 3.1 Table `sign_in_codes` with migration, endpoints, audit log, deletion in `_revoke`; verify with API tests per scenario, also for sign-out and a new sign-in in between and for two redemptions at once on PostgreSQL
- [ ] 3.2 Reading the link and confirmation in the app, "Connect app" in the web client; verify with Vitest that nothing is contacted before the confirmation, for a new, a connected and a signed-in app, an expired code and a redirect; `cargo test` for malformed links and that nothing is logged; WebDriver test for "New app"
- [ ] 3.3 Updates with one notice, progress, download as the other way, end of playback; verify with Vitest per scenario and `cargo test` for a foreign download address
- [ ] 3.4 Manual, acceptance checklist (update and link per system; "Only by hand" with a reason for "Server was updated", "Update that is not signed by the project" and "Older package under a newer version number", which CI and Rust tests prove), roadmap, `CHANGELOG.md`, agent notes
- [ ] 3.5 `traceability update` and `check`, `openspec validate --all --strict`, all linters and tests; archive after `desktop-app`
