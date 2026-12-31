# Tasks

- [ ] 1 Migration `0037` and the two columns of `user_devices`; verify with the migration tests on SQLite and PostgreSQL
- [ ] 2 `refresh` by the table of decision 1, sign-in and code without a previous token; verify in `server/tests/test_users_auth.py` with the scenarios "Answer lost" (several times, also after hours) and "Stolen token used before the answer", two renewals at the same moment, and a sign-in in between
- [ ] 3 Claim `rn`, `SessionInfo.unconfirmed` and the confirmation by requests and the live connection; verify "Stolen refresh token" for both ways (new refresh token, access token by request and by live connection), one write per renewal, an access token without `rn` and one of the renewal before
- [ ] 4 `docs/agent-notes.md`, `CHANGELOG.md`; `traceability update` and `check`, `openspec validate --all --strict`, linters and all server tests
