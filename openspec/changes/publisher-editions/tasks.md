# Tasks

Every test names the scenario it proves (`docs/testing.md`).

## 1. Data model and works

- [ ] 1.1 Migration `0028_publisher_editions` and models: `publications`, `publication_works`, `publisher_searches`, review type and origin, `search_documents.publisher`, `works.title_key`, `persons.name_key`, `publishers.catalogue_job_id`; update `docs/architecture/data-model.puml`; verify upgrade, downgrade and upgrade again on SQLite and PostgreSQL (with search triggers and review rows) and that the diagram renders
- [ ] 1.2 `works.service`: `on_deleted`, `find_persons`, `find_works`, `fill_empty`, `closes_cycle`, `touched`, `lock_creation`; verify with tests for "Last, First", several persons of one name, a cleared field, and the provenance and audit rows of both sources

## 2. Searching and matching (server)

- [ ] 2.1 `Hit.complete` in both adapters (also for a page without a product), `publishers/matching.py` and the building of the query; verify with a table of cases for each rule of the design
- [ ] 2.2 Publications: store, recognise again (link, order number), link, unlink, undo, the hook for deleted works, renaming and deleting a publisher, taking over kept editions; verify with tests
- [ ] 2.3 `WorkAssignmentHandler` and the creation of entries, with persons, originals, suppression and the publisher as `source` (counts with a group filter, `close_source`, `close_suggestion`); name `works > Review list > Medium-confidence candidate` in its test; tick task 3.6 of `review-list`; verify with tests for accept, reject, obsolete, cycle, confirmed products, a rejection before the confirmation, the bulk decision of one publisher, and on PostgreSQL two decisions at the same time and deleting one work while a suggestion for another is accepted
- [ ] 2.4 Jobs `publisher_search` and `publisher_catalogue` with schedule, due selection, waiting, the ten minutes per publisher, the stop after three failures, and changes of the publisher during a job; `jobs.service.is_unfinished`; verify a cancelled manual search leaves the work due, that a publisher answering 429 for ever ends the daily job, and the rest with the fake publisher and a fake clock, also with two processes
- [ ] 2.5 Streams `publishers.editions` and `publishers.searches` and the REST routes with their roles; verify with protocol and API tests for all three roles
- [ ] 2.6 Search filter `publisher` with the raised index version; verify on SQLite and PostgreSQL and with the existing performance tests
- [ ] 2.7 Update `docs/architecture/sync-protocol.md`, `docs/architecture/search-syntax.md` and `server/AGENTS.md`; regenerate `packages/api-types`

## 3. Client, manual and walkthrough

- [ ] 3.1 Work page: editions with unlink and undo, "Search publishers" with the outcomes; verify with Vitest for editors, listeners and without an active publisher
- [ ] 3.2 Review list: row, detail and publisher filter of `work_assignment`; search chip `publisher`; delete dialog of a publisher; texts in both languages; verify with Vitest
- [ ] 3.3 End-to-end test with `tools/fake-publisher`: search a work, accept the suggestion, see edition, arranger and original; verify with Playwright
- [ ] 3.4 Manual in English and German (works, review list, search, publishers without "not searched yet"), walkthrough with screenshots, `client/AGENTS.md`, `CHANGELOG.md`, `docs/agent-notes.md`, `docs/roadmap.md`; verify the manual's tests, screenshot check and build

## 4. Completion

- [ ] 4.1 `traceability update` and `check`, `openspec validate --all --strict`, all linters and tests, the line count of the README if its script is on the branch
