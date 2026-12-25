# Tasks

## 1. Reading files

- [ ] 1.1 Add openpyxl (license files regenerated) and `publishers/spreadsheet.py`: type, encoding, separator, limits, sheets, rows; verify with generated files, including an archive bomb, UTF-16, Windows-1252 and a truncated file
- [ ] 1.2 Column suggestion and conversion of a row into a `Hit` with the reasons for rows not taken over; verify with German and English headings, several persons in a cell and Excel time cells

## 2. Server

- [ ] 2.1 `queries_website`, optional website, `PublisherClient` without a website, activation without terms; verify that existing adapters and a plugin without the attribute behave as before
- [ ] 2.2 Migration 0030, models, data model diagram; verify up and down on both databases
- [ ] 2.3 Upload, import job, generations, report, clean-up of uploads; verify a crash, a cancelled import, a failed import and two imports at the same time
- [ ] 2.4 `PublisherClient.catalogue` and the adapter `catalogue_file`; verify the ranking, and on PostgreSQL that 100,000 products are searched through the index
- [ ] 2.5 Searches after import and activation; verify with an active and an inactive publisher and more than 200 works
- [ ] 2.6 API types, `server/AGENTS.md`

## 3. Client and documentation

- [ ] 3.1 Publisher form, catalogue section, assignment dialog, texts in both languages; verify with Vitest
- [ ] 3.2 End-to-end test: import a generated file, test, activate, accept a suggestion; verify with Playwright
- [ ] 3.3 Manual in both languages, walkthrough, `client/AGENTS.md`, `CHANGELOG.md`, agent notes, roadmap; verify the manual's tests and build

## 4. Completion

- [ ] 4.1 `traceability update` and `check`, `openspec validate --all --strict`, all linters and tests
