# Tasks

## 1. Documentation and data model (done with the split)

- [x] 1.1 Amend ADR 0001: `anthology-publishers` holds only publisher-specific code plugins and profiles; generic adapters are in the core
- [x] 1.2 Amend ADR 0011: in-process plugins (publishers) are loaded from the plugin volume `/data/plugins` via entry points
- [x] 1.3 Add `Publisher.profileRef : String [0..1]` to `docs/architecture/data-model.puml`
- [x] 1.4 Moved: the CSV/Excel catalogue import is the change `publisher-catalogue-import`

## 2. Language model

- [ ] 2.1 Settings with their checks, key from a file; verify that an incomplete configuration stops the start and that the key appears in no log, error or `repr`
- [ ] 2.2 `tools/fake-language-model/` with both interfaces; `core/language_model.py` with both implementations (`anthropic` added, license files regenerated); verify structured answers, every unusable stop reason, timeout, 429, 401, a cut input, a redirect, an oversized answer, and that variables such as `ANTHROPIC_BASE_URL` change nothing
- [ ] 2.3 Migration 0031, models, data model diagram; verify up and down on both databases with existing review entries, counters, pages and editions
- [ ] 2.4 The daily limit; verify with two processes at the limit, the share of the automatic search, and the change of the day in the installation's time zone

## 3. Publishers

- [ ] 3.1 `extraction.py`: text, instructions, schemas, check, stored answers; verify invented values, evidence not on the page, words not in the evidence, swapped names, unknown link numbers, Cyrillic and umlauts, a page with instructions for the model, and that the request contains only instructions and text
- [ ] 3.2 Reservation: header, meta element, `tdmrep.json`; verify each, the first matching rule, no file, and a server error
- [ ] 3.3 `uses_model`, the client's methods, the adapter `language_model`, shared reading of structured data; verify without a model (not offered, not called, publisher unavailable), with structured data (model not called), with and without `result_link`, and that only similar titles are read
- [ ] 3.4 `Hit.from_model` in matching, editions and review, origin `llm`; verify an equal ISWC, a linked edition with other values, an equal order number, and the confidence
- [ ] 3.5 Outcomes, the end of the daily run, removal of the confirmation when changing to this adapter; API types, `server/AGENTS.md`

## 4. Client and documentation

- [ ] 4.1 Form, test search, activation, unavailable publisher, review entry, texts in both languages; verify with Vitest
- [ ] 4.2 End-to-end test with the fake model: set up, test, activate, accept a suggestion; verify with Playwright
- [ ] 4.3 Manual in both languages (configuration with a self-hosted and a hosted example, context length, what is sent, costs and limit; publishers page), walkthrough, `deploy/` with a commented example and secret, `CHANGELOG.md`, agent notes, roadmap; verify the manual's tests and build

## 5. Completion

- [ ] 5.1 Try one self-hosted and one hosted model by hand with generated pages (entry in `docs/acceptance/checklist.md`)
- [ ] 5.2 `traceability update` and `check`, `openspec validate --all --strict`, all linters and tests
