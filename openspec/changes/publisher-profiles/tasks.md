# Tasks

## 1. Profiles (server)

- [ ] 1.1 Migration `0029_publisher_profiles`, model and `docs/architecture/data-model.puml`; verify upgrade and downgrade on SQLite and PostgreSQL
- [ ] 1.2 `publishers/profiles.py`: parsing and limits, reading from an address through `Network.get` with content types, size limit and checked redirects; verify with tests for valid and invalid documents, other content types, size, redirects and internal addresses
- [ ] 1.3 `profiles/read` and creating a publisher with a profile; verify with tests for edits before saving, a missing adapter and refused roles
- [ ] 1.4 Three-way comparison as a pure function, `GET …/profile`, `POST …/profile/update` through `update_publisher`, removing the profile; verify with tests for local changes, conflicts, another adapter type, the activation gate and versions that changed meanwhile
- [ ] 1.5 Job `publisher_profiles` with weekly schedule and check on demand, state in `publishers.list`; verify with tests for a newer, an equal and an older version, another `id` and an unreachable address

## 2. Plugins (server and deployment)

- [ ] 2.1 `ANTHOLOGY_PLUGINS_DIR`, loading at startup, plugin list and `GET /publishers/plugins`; verify with generated plugins: working, failing, wrong interface version, name taken, removed again
- [ ] 2.2 Folder in the image, read-only volume in `deploy/compose.yaml` and the Quadlet files, `docs/install.md`; verify that the image starts with an empty and with a missing folder

## 3. Client and documentation

- [ ] 3.1 Import from file and address into the publisher form, update dialog with the choice per field, "update available" and failed checks in the list, plugin list; texts in both languages; verify with Vitest
- [ ] 3.2 End-to-end test: import a profile for `tools/fake-publisher`, test and activate it, apply a newer version; verify with Playwright
- [ ] 3.3 Manual in English and German with the profile format, walkthrough, `server/AGENTS.md`, `client/AGENTS.md`, `CHANGELOG.md`, `docs/agent-notes.md`; regenerate `packages/api-types`; verify the manual's tests and build

## 4. Completion

- [ ] 4.1 `traceability update` and `check`, `openspec validate --all --strict`, all linters and tests, the line count of the README
