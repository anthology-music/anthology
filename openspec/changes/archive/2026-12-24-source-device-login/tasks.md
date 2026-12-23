# Tasks

## 1. Contract and fake service

- [x] 1.1 Extend `docs/architecture/source-service-api.md` (login method, device endpoints, logout, rules for sessions and messages) and clarify ADR 0017; verify that every field and error in design decisions 1, 2 and 4 is described
- [x] 1.2 Add the device login to `tools/fake-source-service/` (enabled by an environment variable; confirm, refuse and expire from tests; logout for both methods) and its README; verify with its own tests, including start while pending and `POST /v1/login` refused

## 2. Server

- [x] 2.1 Add `source_services.login_method` with a migration (next free revision), fill it in `check`, include it in the snapshot comparison, and update `docs/architecture/data-model.puml`; verify the migration on SQLite and PostgreSQL
- [x] 2.2 Client methods for the device login and logout; `_observe` never sends fields to a device service; verify with tests for a device service that is logged out, one with a revoked session, and an unknown method
- [x] 2.3 Routes to start, read and cancel a device login with link validation and an immediate check on `done`; verify with tests for confirmed, expired, refused, unsafe link, second admin, no token in the answers, and non-admins refused
- [x] 2.4 Logout that ends the session in the service and reports whether it ended (refined in 3.3); verify with tests for both methods, an unreachable service and a service without logout
- [x] 2.5 `login_method` in `LoginOut` and the stream row, `login_required` for device logins; update `server/AGENTS.md`, regenerate `packages/api-types`; verify with the stream test and a clean `pnpm api-types`

## 3. Review findings: a reliable logout, module boundaries

- [x] 3.1 Complete the contract: failures of `POST /v1/login/device`, temporary renewal failures, limits, concurrent `GET`s, `waiting_reason`, `login_required` for downloads, tasks during a logout, cancelling a task, a logout that always deletes the local session; the fake service follows it (task waits while logged out, failing start for tests); verify with its tests
- [x] 3.2 Move the link check, the reading of device answers and the check on `done` from `api.py` to the service layer; refuse device calls on incompatible services (409) and `PUT` for other methods than `fields`; verify with tests, including an unknown method and a device service that list fields, two different admins, and an unreachable service (502)
- [x] 3.3 `logout_pending` and `session_lease_until` in the migration of this change (downgrade a database that ran its first version) and the data model: repeated logout, new login during an outstanding logout, `session` in the answer, `logout_pending` in `LoginOut`; regenerate `packages/api-types`, update `sync-protocol.md` and `server/AGENTS.md`; verify with tests for unreachable field and device services that come back with their session, a service without logout, one that answers the logout with an error, an incompatible one, and a logout by an editor
- [x] 3.4 Make `check` safe against overlapping changes and re-logins with the session lease (design decision 8); verify with two `SourceServices` on one database and a transport that pauses requests: a check during a logout, a repeated logout while a new login starts, two admins starting at once with an outstanding logout, a repeated field login overtaken by a logout

## 4. Orders wait for the login

- [x] 4.1 `ItemResult.wait_seconds` in `jobs`: the runner frees the slot and tries again; verify with runner tests for more waiting jobs than slots, cancel, pause and resume, takeover, restart and `parallel_items` above 1, and resume while the item still runs; add the hook `on_cancelled`; on SQLite and PostgreSQL; describe it in `server/AGENTS.md`
- [x] 4.2 `waiting_reason` on order items (migration of this change, data model, `OrderItemRow`), set for rate limits and missing logins; the download handler waits without a slot when logged out; verify with tests: logged out before the start and during a task, continued after the login, the last item waiting or paused, more waiting orders than slots with the service unreachable, cancelled while waiting; regenerate `packages/api-types` and update `sync-protocol.md`
- [x] 4.3 Cancelled orders import their downloaded tracks from a folder of their own and delete incomplete files (`cleanup_pending`, design decision 9, Cancel; temporary names in the contract and the fake service); verify with tests: service unreachable during the cancel and back later, service no longer configured, a crash before the import, no symbolic link followed, some tracks downloaded and one half written, none downloaded, all remaining tracks waiting for a login, a service without task cancel, and a new order that requests only the missing tracks; mention it in the manual (both languages) and `CHANGELOG.md`

## 5. Client and manual

- [x] 5.1 Device login and logout in `SourceSettings.vue` with German and English texts; verify with Vitest: link with and without code, all outcomes, polling stops when done or closed, the three logout answers, failed cancel and logout, no form for unknown methods, restart offered when `done` has no effect, login message replaced
- [x] 5.2 Order items show why they wait (rate limit, missing login, or just waiting), in German and English; verify with Vitest
- [x] 5.3 End-to-end test with a second fake service that uses the device login; verify that the source becomes available after the confirmation
- [x] 5.4 Manual page `administration/sources` in English and German, `CHANGELOG.md` and `docs/agent-notes.md`; verify with the manual's tests and build

## 6. Integration

- [x] 6.1 Run all server, client, fake service and manual checks and `openspec validate --all --strict`; verify that all pass

## Workflow follow-up

- Implement the contract in `anthology-source-streamrip` (separate repository) and check it with a real Tidal login.
- Archive the change on this branch once all tasks are done, then open the pull request.
