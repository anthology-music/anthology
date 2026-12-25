# Tasks

## 1. Profiles (server)

- [x] 1.1 Migration `0029_publisher_profiles`, model and `docs/architecture/data-model.puml`; verify upgrade and downgrade on SQLite and PostgreSQL
- [x] 1.2 `publishers/profiles.py`: parsing, limits, own error codes, normalised values; verify with tests for valid and invalid documents, an unknown format and errors without input
- [x] 1.3 Reading from an address with the parameters of `Network.get`; verify with tests for content types, size, total time, redirects, internal, listed and link-local hosts
- [x] 1.4 `profiles/read`, creating a publisher with a profile, removing the profile; verify with tests for edits before saving, a missing adapter, the same profile twice and "Only admins"
- [x] 1.5 Three-way comparison as a pure function; verify with table tests for local changes, conflicts, defaults, added and removed options and another adapter type
- [x] 1.6 `profile/compare` and `profile/update` with the token; verify with tests for a newer version at the address and as a file, the same, an older and another profile, a changed document, the activation gate, the rate limit only, an invalid choice, a changed publisher, an update without a taken value, and two updates at the same time on PostgreSQL

## 2. Plugins (server and deployment)

- [x] 2.1 Helper for entry points outside the plugin folder, used by publishers and outputs; `ANTHOLOGY_PLUGINS_DIR`, guarded loading, plugin list, `GET /publishers/plugins`; verify with generated plugins: working, damaged metadata, `SystemExit`, invalid adapter, wrong interface version, name taken (built-in and plugin), an output, removed again; the damaged plugin with the whole app started, including the outputs
- [x] 2.2 Root-owned folder in the image, read-only volume in `deploy/compose.yaml` and the Quadlet files, command in `docs/install.md`; verify that the image starts with an empty and with a missing folder and cannot write to it

## 3. Client and documentation

- [ ] 3.1 Import from file and address into the publisher form, "Look for a newer version" and "Open a newer file", update dialog with a choice per value and marked conflicts, removing the profile, plugin list; texts in both languages; verify with Vitest
- [ ] 3.2 End-to-end test: import a profile for `tools/fake-publisher`, test and activate it, apply a newer version; verify with Playwright
- [ ] 3.3 Manual in English and German with the profile format, walkthrough, `server/AGENTS.md`, `client/AGENTS.md`, `CHANGELOG.md`, `docs/agent-notes.md`, `docs/roadmap.md`; regenerate `packages/api-types`; verify the manual's tests and build

## 4. Completion

- [ ] 4.1 `traceability update` and `check`, `openspec validate --all --strict`, all linters and tests, the line count of the README
