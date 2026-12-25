# Tasks

## 1. Documentation and data model (done with the split)

- [x] 1.1 Amend ADR 0001: `anthology-publishers` holds only publisher-specific code plugins and profiles; generic adapters are in the core
- [x] 1.2 Amend ADR 0011: in-process plugins (publishers) are loaded from the plugin volume `/data/plugins` via entry points
- [x] 1.3 Add `Publisher.profileRef : String [0..1]` to `docs/architecture/data-model.puml`
- [x] 1.4 Moved: the CSV/Excel catalogue import is the change `publisher-catalogue-import`

## 2. Language model

- [x] 2.1 Settings with their checks, key from a file; verify that an incomplete configuration stops the start and that the key appears in no log, error or `repr`
- [x] 2.2 `tools/fake-language-model/` with both interfaces; `core/language_model.py` with both implementations (`anthropic` added, license files regenerated); verify structured answers, every unusable stop reason, timeout, 429, 401, an input cut to 4,096 tokens (also that neither instructions nor schema contain the code words), a redirect, an oversized answer, and that `ANTHROPIC_*` and proxy variables change nothing
- [x] 2.3 Migration 0031, models, data model diagram; verify up and down on both databases with existing review entries, counters, pages and editions
- [x] 2.4 The daily limit with shares; verify with two processes at the limit, repeated attempts, and the change of the day in the installation's time zone

## 3. Publishers

- [x] 3.1 `extraction.py`: text, instructions, schemas, check, stored answers; verify a title in a `header` inside `article`, a page wrapped in a form, every row of the design's table with a passing and a failing value, mixed names, `3:05` for `5:03`, quotes, dashes, `3½`, Cyrillic, unknown link numbers, a page with instructions, and that the request contains only instructions and text
- [x] 3.2 Reservation: header, meta element, `tdmrep.json`; verify each, the first matching rule, wildcards, no file, a server error, invalid JSON, and a file forbidden by robots.txt
- [x] 3.3 `uses_model` filtered at the start, `GET /publishers/language-model`, the client's methods, the adapter `language_model`, shared reading of structured data, success of a test search; verify without a model (list, detail, profile, test, activation), with full and sparse structured data, with and without `result_link`, which product pages are read, a plugin that takes the name, and one with `reads_catalogue` as well
- [x] 3.4 `from_model` in matching, editions and review, origin `llm`; verify an equal ISWC, a linked edition, an open suggestion, better data later, an ISMN at another publisher, another address, two instrumentations, one product waiting for two works, sparse data later, an edition of a deleted publisher, and a rejection
- [x] 3.5 One request per run, outcomes, the end of the daily run, confirmation per host; verify a cancelled job, a deactivated publisher, a second job with one slot, ten minutes, a limit reached in the daily run, a second publisher in the same manual search, a changed host with two processes starting together, and a process with the old host; API types, `server/AGENTS.md`

## 4. Client and documentation

- [x] 4.1 Form, test search, activation, unavailable publisher, review entry, texts in both languages; verify with Vitest
- [x] 4.2 End-to-end test with the fake model: set up, test, activate, accept a suggestion; verify with Playwright
- [x] 4.3 Manual in both languages (configuration with a self-hosted and a hosted example, context length, what is sent, costs and limit; publishers page), walkthrough, `deploy/` with a commented example and secret, `CHANGELOG.md`, agent notes, roadmap; verify the manual's tests and build

## 5. Completion

- [ ] 5.1 Try one self-hosted and one hosted model by hand with generated pages (entry in `docs/acceptance/checklist.md`) – not done before archiving: no real model was available; stays open as A5 in the checklist
- [x] 5.2 `traceability update` and `check`, `openspec validate --all --strict`, all linters and tests
