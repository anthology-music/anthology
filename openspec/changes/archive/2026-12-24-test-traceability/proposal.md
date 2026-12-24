# Proposal

## Why

The specs hold 372 scenarios, and the tests cover several levels, but nothing shows which test proves which scenario. A scenario without a test is found by chance only, and a changed scenario does not point to the tests that have to follow. The test levels are not defined either, and checks with real devices and services happen without a record.

## What Changes

- **Test levels:** a document defines unit, integration, system and acceptance tests, with their place in the repository and what each has to prove.
- **Traceability:** a test names the scenarios it covers. A tool compares them with the specs and reports scenarios without a test, references to scenarios that do not exist, and where each scenario is tested (server, tagger, client, end to end, by hand).
- **CI check:** every new scenario needs a test. The scenarios without a reference today are kept in a list that may only get shorter; correcting the heading of a listed scenario moves its entry.
- **Acceptance:** a checklist for each release with real devices and services (Raumfeld speakers, source services, SELinux host), with the result recorded.
- **Coverage:** line coverage of server and client is measured and shown in CI, without a minimum.

Not part of this change: references for all existing scenarios (they follow step by step with the work on each domain), missing tests for existing scenarios, a minimum coverage, and further browsers in the end-to-end tests.

## Capabilities

### New Capabilities

None. The change concerns how Anthology is developed, not how it behaves; the change sets `skip_specs`.

### Modified Capabilities

None.

## Impact

- **Prerequisite:** `source-device-login` is merged, since it changes the scenarios of `sources` and `jobs`.
- **Domains:** none.
- **Tools:** new `tools/traceability/` (Python standard library only; pytest and ruff for its own checks).
- **Tests:** a pytest marker, comments in Vitest and Playwright tests; first references in `sources` and `jobs`.
- **CI:** a new workflow for the check; coverage in the server and client jobs. Standard runners only.
- **Documentation:** new `docs/testing.md` and `docs/acceptance/`; additions to `AGENTS.md`, `CLAUDE.md`, `docs/releasing.md` and the agent roles.
- **Dependencies (development only):** `pytest-cov` (MIT) with `coverage` (Apache-2.0), `@vitest/coverage-v8` (MIT). `tools/licenses` covers production dependencies only, so these and their transitive packages are checked by hand.
- **Data model:** none, no migration.
- **Non-functional requirements:** none.
