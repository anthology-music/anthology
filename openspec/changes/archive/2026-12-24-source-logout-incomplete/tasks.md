## 1. Interface

- [x] 1.1 `docs/architecture/source-service-api.md`: add `logout_incomplete` to the error codes; rewrite `POST /v1/logout`: `204` only if nothing of the session is stored any more (still also when the provider cannot be asked to revoke it, and when the service was logged out already); if the stored session cannot be deleted, the service ends the session in its memory, reports `logged_in: false` and answers `500` `logout_incomplete` with a `message`; every further logout tries the deletion again; the core keeps such a logout outstanding whatever `logged_in` says. As long as anything of the session is stored after a logout, the service answers `logout_incomplete`, whatever else failed; a failed revocation alone is still `204`. Replace "A logout always deletes the local session and answers `204` …" accordingly, and replace "After any other failure the core keeps the source logged out and repeats the logout" by the real rule: after any other failure the core repeats the logout, unless `health` reports `logged_in: false` and no device login is pending. Verify: the manual builds with the page (`pnpm --filter @anthology/manual build`).

## 2. Fake source service

- [x] 2.1 `POST /test/session-storage {"writable": false}` in `tools/fake-source-service`: until it is writable again, a logout ends the session in memory and cancels the device login but keeps the stored session (`session_file` if set) and answers `500` `logout_incomplete`; nothing is left to delete (`204`) if no session was stored. For services without `session_file` keep the stored session in the state, so that field and device logins can both be tested. README text. Verify: a test in `tools/fake-source-service/tests` for failing, repeated and successful deletion, and for a restart with the left-over session file.

## 3. Core

- [x] 3.1 `SourceServices._logout_marked`: raise `logout_incomplete` before every rule that can end the logout, without asking `health`. Verify in `server/tests/test_sources.py`, for `fields` and `device`, naming `sources > Source service logout > Session cannot be deleted`: the answer is `pending`; the source stays unavailable and `logout_pending` over a check although the service reports `logged_in: false`; the same after a restart of a device service that loads its left-over session; each check repeats the logout; a new login is refused; once the deletion works, a check clears the marker and nothing is stored any more. For the restart, the `logged_in()` helper needs a way to pass `session_file`, the restarted fake is set to not writable before the check, and the test first asserts that it reports `logged_in: true`.
- [x] 3.2 The docstring of `LogoutOut` (`server/anthology/sources/schemas.py`) says when `pending` is answered: also when the service could not delete its stored session. Verify: `pnpm api-types` run, the result is part of the change.

## 4. Client and manual

- [x] 4.1 The text `sources.settings.logoutPending` (German, English) is also true for a service that answers but cannot delete its session: not confirmed yet, repeated as soon as the service answers until it succeeds. Verify: the settings tests in `client/test/sources.test.ts` check the new wording (they show only a part of the new scenario, so they do not name it).
- [x] 4.2 `manual/administration/sources.md` and `manual/de/administration/sources.md`: a service that cannot delete its stored session stays unavailable, the logout is repeated; check that its state volume is writable. `CHANGELOG.md`: extend the "Source services" entry under Unreleased. Verify: manual tests and build.

## 5. Checks

- [x] 5.1 Server tests of `sources` on SQLite and the full server suite, fake service, client and manual tests, linters, `traceability check` and `openspec validate --all --strict` are green.
