# Tasks

## 1. Pull request 1: server and web client

- [ ] 1.1 Signed list of packages: `release.py` writes and signs `packages.json`, `desktop.yml` signs on tags with the secret and in pull requests with a key made at run time; the public key in server and app and their comparison in `release.py check`; `docs/releasing.md` with creating, storing and backing up the key; verify in `server/tests/test_release_tool.py`
- [ ] 1.2 Module `client_apps`: verification of list and files; verify with tests for a valid list, a wrong key, a changed file, a wrong size and another version, against signatures made by Tauri's signer
- [ ] 1.3 Job `client_apps.fetch` with settings, folder by hand, clean-up and shared jobs; verify against a fake release server: success, broken connection, missing release, redirect to a foreign host, switched off, no request without a user's action
- [ ] 1.4 API with signed downloads, `pnpm api-types`; verify with API tests, also without a sign-in
- [ ] 1.5 `ANTHOLOGY_TLS_CA_FILE`; verify with tests for an authority, a private key, several certificates, no authority
- [ ] 1.6 Page "Apps"; verify with Vitest per system and state, and with an end-to-end test against the fake release server
- [ ] 1.7 Manual in both languages (getting the app, folder by hand, setting, certificate per system, Let's Encrypt), walkthrough, `docs/install.md`, `CHANGELOG.md`, domain table (`client_apps`), agent notes

## 2. Pull request 2: app

- [ ] 2.1 Proof first: an installed app replaces itself with a signed newer one on Windows and macOS and starts, and the link opens the installed app on all three systems; in the workflow `desktop`. **Stop and revisit the design if a system blocks it**
- [ ] 2.2 Table `sign_in_codes` with migration, endpoints, audit log, clean-up; `docs/architecture/data-model.puml`; verify with API tests per scenario, also for two redemptions at the same time on PostgreSQL
- [ ] 2.3 Link and confirmation in the app, "Connect app" in the web client; verify with Vitest that nothing is contacted before the confirmation, for a new, a connected and a signed-in app, and for malformed links; `cargo test` for reading the link
- [ ] 2.4 Updates with notice, download as the other way, end of playback; verify with Vitest per scenario and `cargo test` for a wrong signature and an older version
- [ ] 2.5 Manual, acceptance checklist (update and link per system), roadmap, agent notes, `CHANGELOG.md`
- [ ] 2.6 `traceability update` and `check`, `openspec validate --all --strict`, all linters and tests
