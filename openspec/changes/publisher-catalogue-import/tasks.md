# Tasks

## 1. Reading files

- [x] 1.1 Add openpyxl and defusedxml (license files regenerated) and `publishers/spreadsheet.py`: type, encoding, separator, limits, sheets, rows; verify with generated files, including an archive bomb, UTF-16, Windows-1252, a truncated file, `.xls`, PDF and a wrong declared size
- [x] 1.2 Column suggestion and conversion of a row into a `Hit` with the reasons for rows not taken over; verify with German and English headings, repeated and empty headings, several persons in a cell, durations as Excel cells and as CSV, and a grade turned into a date

## 2. Server

- [x] 2.1 `reads_catalogue`, optional website, the client that refuses requests, activation without terms; verify that existing adapters and a plugin without the attribute behave as before, and that a catalogue adapter with a website cannot request anything
- [x] 2.2 Migration 0030, models, data model diagram; verify up and down on both databases with existing tests, pages, searches, profiles and editions
- [x] 2.3 Upload, preview, import job, generations, report, clean-up of uploads; verify a crash before and after the switch, a second runner after a lost lease, a cancelled and a failed import, two imports at once, a deleted publisher and an adapter changed meanwhile
- [x] 2.4 `PublisherClient.catalogue`, the adapter `catalogue_file`, `Hit.key` in `editions`, trigrams per word; verify titles in Cyrillic and Japanese, two arrangements with one number, a corrected name, a column assigned later, the ranking with more than 200 equal titles, a publisher deleted and registered again, a change from website to file, and on PostgreSQL the use of the index and the budget with 100,000 products
- [x] 2.5 What follows an import, and the job `publisher_file_search` for import, activation and daily run; verify with an active and an inactive publisher, more than 200 works, a running and a paused earlier job, an import during a search, an original with an edition, and additions of a confirmed product
- [x] 2.6 Lock order: own job before the catalogue row, `delete_publisher`, `review._close` in sets; verify on PostgreSQL with two imports, a deletion and a decision at the same time, and that the audit and change entries of closed suggestions are as before
- [x] 2.7 API types, `server/AGENTS.md` (adapters, catalogue, lock order)
- [x] 2.8 Another website of a publisher with a catalogue: close undecided suggestions and make their works due again, remove the old links from the last test search; verify that no old link is shown and that a plain original with a suggestion is searched again after the activation

## 3. Client and documentation

- [x] 3.1 Publisher form and list without website, catalogue section, assignment dialog, test and activation view, texts in both languages; verify with Vitest
- [x] 3.2 End-to-end test: import a generated file, test, activate, accept a suggestion; verify with Playwright
- [x] 3.3 Manual in both languages, walkthrough, `client/AGENTS.md`, `CHANGELOG.md`, agent notes, roadmap; verify the manual's tests and build

## 4. Completion

- [x] 4.1 `traceability update` and `check`, `openspec validate --all --strict`, all linters and tests
