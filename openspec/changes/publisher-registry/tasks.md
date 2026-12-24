# Tasks

Every test names the scenario it proves (`docs/testing.md`).

## 1. Foundation (server)

- [x] 1.1 Move `Schedule` and its table model to `server/anthology/core/request_slots.py` with the interval as an argument; add `try_reserve` and `forget`; verify that the existing `metadata_lookup` tests pass unchanged in what they assert, and `try_reserve` with two instances on one database (SQLite and PostgreSQL)
- [x] 1.2 Migration `0027_publishers`: `publishers`, `publisher_tests`, `publisher_pages`, `lookup_schedule.target` with 64 characters, indexes on foreign keys; models in `publishers/models.py`; update `docs/architecture/data-model.puml` and verify that it renders; verify upgrade and downgrade on SQLite and PostgreSQL (the downgrade removes the publishers' slots before it narrows the column)
- [x] 1.3 `tools/fake-publisher` with lint and tests; add it to the paths of the `server`, `client`, `images` and `manual` workflows where the other fakes are, to the lint steps and to `.github/dependabot.yml`; verify its tests

## 2. Requests to publishers (server)

- [x] 2.1 Add `beautifulsoup4` and `protego` (license check, `THIRD_PARTY_LICENSES.md`); `PublisherClient` with origin, address check, connection to the checked address, redirects, content type, size, user agent and `ANTHOLOGY_PUBLISHERS_PRIVATE_HOSTS`; verify every scenario of "Protection of the internal network" with an injected resolver and the local fake, and unit tests for special addresses (mapped, 6to4, NAT64, Teredo, multicast, 100.64.0.0/10, link-local); verify the certificate check with a local TLS server and a test CA (right name accepted, wrong name refused), that the connection falls back to the next address, and for "Address changes after the check" that the injected transport got the checked address and the resolver was asked once
- [x] 2.2 robots.txt, slots, overload and the stored outcomes with their clean-up; verify the scenarios of "Fair use of publisher sites" (existing gap "Disallowed path" included), `Crawl-delay`, `Retry-After` as a date, robots.txt sent as an HTML page, over 500 KB and answered with 429
- [x] 2.3 Set the httpx logger to WARNING; verify that a request's URL does not appear in the log

## 3. Adapters and registry (server)

- [x] 3.1 Adapter protocol and entry points, `structured_data` and `html_selectors` with validation and normalisation; verify the scenarios of "Generic adapters without code", "Adapter types > Configurable adapter without code" (existing gap) and unit tests for ISMN, duration, broken and deeply nested JSON-LD
- [x] 3.2 Registry service, REST API and stream `publishers.list`; verify the scenarios of "Publisher registry" and "Activation gate", all roles, a duplicate name and the audit entries
- [x] 3.3 Job `publisher_test` with waiting, time limit, cancellation, unexpected errors, masked addresses and a publisher deleted or changed meanwhile; verify the scenarios of "Test search", a short overload after which the test continues and ends with hits, two processes starting a test at once, and that job titles and `job.items` contain neither an address nor the search term
- [x] 3.4 Update `docs/architecture/sync-protocol.md`, `server/AGENTS.md` (publisher adapters; outgoing requests to addresses entered by users go through `PublisherClient`), `docs/install.md` and the deployment files (`ANTHOLOGY_PUBLISHERS_PRIVATE_HOSTS`); regenerate `packages/api-types`

## 4. Client, manual and walkthrough

- [ ] 4.1 `client/src/features/publishers/` with the settings section for admins (list, editor from the adapter's fields with errors at the field, test search with progress, hits and requests, terms, activate/deactivate), texts in both languages; verify with Vitest, also that editors do not see it
- [ ] 4.2 End-to-end test with `tools/fake-publisher`: add a publisher, test it, confirm the terms and activate it; verify with Playwright
- [ ] 4.3 Manual pages in English and German (publishers, configuration), stating that the operator is responsible for the terms of use and that works are not searched yet; walkthrough with screenshots of the editor and the test search; `client/AGENTS.md`, `CHANGELOG.md`, `docs/agent-notes.md`; verify the manual's tests, screenshot check and build

## 5. Completion

- [ ] 5.1 Adjust the open change `publisher-adapters-core-split`: task 2.1 is only CSV/Excel import now, and its profile scenario also names the confirmation of the terms of use
- [ ] 5.2 `traceability update` and `check`, `openspec validate --all --strict`, all linters and tests
