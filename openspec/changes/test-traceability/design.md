# Design

## Context

Tests exist in pytest (server, tagger, tools), Vitest (client) and Playwright (end to end). Scenarios are Markdown headings in `openspec/specs/<domain>/spec.md`. Scenario names are not unique, even within one spec: `sources` has two called "Service restarted". New scenarios reach the main specs when a change is archived. Usually that happens before its pull request is opened, but a change may stay open after its implementation: `raumfeld-output` waits for its hardware check, and other changes are delivered in several pull requests.

## Goals / Non-Goals

**Goals:** one notation for all test tools; a check of seconds that needs no database and no test run; no unnoticed new gaps, old ones visible.

**Non-Goals:** judging whether a test is good (this stays with the review); a second store for requirements beside OpenSpec; generated tests.

## Decisions

### 1. A reference in the test, no test framework for requirements

A scenario is named by `<spec> > <requirement> > <scenario>`, exactly as in the headings.

```python
@pytest.mark.scenario("sources > Device login > Login expired")
async def test_device_login_expired(...): ...
```

```ts
// @scenario sources > Device login > Login expired
it('offers to start again when the login is expired', ...);
```

A test may name several scenarios, and a scenario may have several tests. In Python a long reference may be split into adjacent string literals (line length), and the marker stands on test functions only, not in `pytestmark`, on classes or in `pytest.param`; the tool reports it elsewhere. In TypeScript the comments stand directly above the test, for Vitest and Playwright alike, and do not change how tests run. The separator is ` > `, since headings already contain `/` ("128 kbit/s").

*Alternatives:*
- `pytest-bdd` or `behave`: the scenarios would have to exist a second time as `.feature` files, the existing tests would have to be rebuilt, and client tests would stay outside.
- StrictDoc, Doorstop or Sphinx-Needs: made for traceability, but with their own store of requirements beside OpenSpec.
- Generated IDs in the specs: stable when a heading changes, but OpenSpec knows no IDs, and a changed heading should lead to the test being looked at.

### 2. The tool reads files, it does not run tests

`tools/traceability/` reads the specs, the Python tests of `server/` and `services/tagger/` with `ast`, and the TypeScript tests in `client/test/` and `client/e2e/` line by line. The tests in `tools/*/tests` are left out: they prove the fakes and generators, not Anthology.

Known scenarios are those of `openspec/specs/` and of the delta specs of open changes (`openspec/changes/*/specs/`, without `archive/`). A reference to a scenario that exists only in an open change is valid and reported as pending. Only scenarios of the main specs need a test. In delta specs, scenarios below `ADDED` and `MODIFIED` count as known; `RENAMED` makes the scenarios of the main spec known under the new requirement name as well; `REMOVED` adds nothing.

The check fails on:

- a reference to an unknown scenario;
- a scenario without a test that is neither in the list of known gaps nor marked "only by hand" (decision 5);
- an entry in that list that has a test by now, is marked "only by hand", or no longer exists;
- headings it cannot read reliably: the same key twice within one file, the separator inside a heading, a `####` heading that is not a scenario, a spec in `openspec/specs/` without scenarios;
- references that prove nothing: a Python marker on something pytest does not collect or with an argument that is not a literal string; a TypeScript comment that is not followed by a test; a reference on a test that never runs (`skip` without a condition, also on its class or in `pytestmark`, `it.skip`, `it.todo`, `test.fixme`), and `describe.skip` in a file with references.

Tests skipped under a condition count, such as those for PostgreSQL only, because CI runs them.

The report shows per spec the number of scenarios, the covered ones and where they are tested, in the terminal and as the summary of the CI job. It also lists, without failing, scenarios whose text differs from the base while their heading is unchanged, with their tests. For each open change it lists, without failing, how many of its new scenarios have a reference and which have none.

### 3. The list of known gaps only gets shorter

`tools/traceability/gaps.txt` starts with all scenarios without a reference, sorted, one per line. An entry added compared with the base is an error, with one exception: an entry may move. A new entry is accepted as a move only if all of this holds: its scenario is not in the main specs of the base; an entry of the base list in the same spec has disappeared from both the main spec and the list; and the text below both scenario headings is identical apart from white space. Each old entry allows one new one. Correcting a heading and changing the text of an untested scenario therefore need two pull requests, or a test. Without moves, nobody could correct a heading in specs that are not implemented yet (`cd-import`, `publishers`, `sheet-music`, `video`). The report shows moves.

The base is:

- *pull request:* the first parent of the merge commit (checkout with `fetch-depth: 2`), so a branch behind `main` reports nothing wrong;
- *locally:* the merge base with `origin/main`;
- *push to `main`:* none; only the consistency of specs, references and list is checked.

A base that cannot be resolved is an error. "No list yet" is accepted only if the base commit is there and does not contain the file; otherwise a wrong checkout would switch the check off unnoticed.

One command creates the list and refuses if the base already has one. Another removes closed entries and carries out moves. Neither adds any other entry.

### 4. Test levels

| Level | Proves | Where |
|---|---|---|
| Unit | a rule or calculation without database, network or app | server, tagger and client tests |
| Integration | a domain through its API or streams, a view against a faked server, a contract between services, a performance budget of the server | server, tagger and client tests |
| System | a user's way through the running application; an installation | `client/e2e/`, `deploy/smoke-test.sh` |
| Acceptance | the application with real devices and services | checklist per release, by a person |

`docs/testing.md` defines the levels and says when a second one is worth it. The report does not claim a level: unit and integration tests share folders, and a marker that nothing checks would soon be wrong. It shows the place instead: server, tagger, client, end to end, by hand. The smoke test is a shell script and carries no references. Existing tests are not moved.

Every scenario needs at least one automated test or an "only by hand" entry with a reason.

### 5. Acceptance checklist

`docs/acceptance/checklist.md` lists the checks with their steps. Two notations refer to scenarios, and the tool checks both:

- `Covers: <key>`: in addition to automated tests; it does not close a gap.
- `Only by hand: <key> – <reason>`: closes it. The reason is required, and the report lists these scenarios separately.

Use cases and user stories are linked, not repeated (`docs/requirements/README.md`). The hardware check that `raumfeld-output` waits for is part of the list.

Each entry says when it is checked: *before the tag*, with the image of the release commit or a release candidate, or *after the release*, where the published package is needed (SELinux host). The result is kept as `docs/acceptance/<version>.md`: date, version, commit, devices, and passed, failed or not checked with a reason for each entry. It is committed in a pull request after the release, and contains no personal data, account names or addresses. A failed entry before the tag blocks the release; "not checked" is allowed with a reason while releases are pre-releases.

### 6. Coverage

`pytest-cov` measures the SQLite run of the server, with `source = ["anthology"]` and `concurrency = ["greenlet", "thread"]`, since SQLAlchemy's asyncio layer runs on greenlets. `@vitest/coverage-v8`, in the version of `vitest`, measures the client with `src/**/*.{ts,vue}`, so that files no test loads count too. The numbers appear in the summary of the job with the note that paths for PostgreSQL only are missing; nothing is sent to an external service.

### 7. A workflow of its own

`.github/workflows/traceability.yml` runs without path filters on every pull request, whatever its base branch, and on pushes to `main`. The maintainer can make it a required status for `main` in the repository settings; without that, a red check does not prevent a merge. The push run is needed because two pull requests can each be green and break together, for example when one renames a heading and the other refers to it. The workflow also runs the tool's lint and tests and `openspec validate --all --strict`, which no workflow runs today. The tool has its own `pyproject.toml` and `uv.lock`, like the library generator.

## Risks / Trade-offs

- [A reference does not prove that the test checks the scenario] → the architect and the acceptance review look at it; `docs/testing.md` says so.
- [References added only to satisfy the check] → the same reviews; the report shows tests that name many scenarios.
- [Renaming a heading breaks references] → intended; the message names the closest existing scenario.
- [A move hides a new scenario behind a removed one] → only with identical text, and shown in the report.
- [Parallel pull requests conflict in the list] → conflicts are removals only; the command for closed entries resolves them.
- [The list of gaps stays long] → every change that touches a requirement covers all of its scenarios.
- [Open changes such as `publishers-core` were planned without references] → whichever merges second adds them.
