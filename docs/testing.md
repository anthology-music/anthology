# Testing

Which tests Anthology has, what each level has to prove, and how a test says which scenario of
the specs it proves (change `test-traceability`).

## Test levels

| Level | Proves | Where |
|---|---|---|
| Unit | a rule or calculation without database, network or app | `server/tests`, `services/tagger/tests`, `client/test`, `client/src-capacitor/android/app/src/test` |
| Integration | a domain through its API or streams, a view against a faked server, a contract between services, a performance budget of the server | `server/tests`, `services/tagger/tests`, `client/test` |
| System | a user's way through the running application; an installation | `client/e2e` (the desktop app on Linux: `client/e2e/desktop`, run by `tools/desktop-check/linux.sh`; the Android app: `client/e2e/android`, run by `tools/android-check/linux.sh`), `deploy/smoke-test.sh` |
| Acceptance | the application with real devices and services | [checklist per release](acceptance/checklist.md), by a person |

One level is usually enough: test a behavior where it is decided. Add a second level when the
first cannot see what the user gets, for example a view that has to show what the server
reports, or a way through several domains that only works when they are wired together.
Unit and integration tests share folders; nothing marks a test with its level.

## Scenarios and tests

Every scenario of `openspec/specs/` needs at least one automated test or an "only by hand" entry
with a reason. A scenario is named by `<spec> > <requirement> > <scenario>`, exactly as in the
headings.

Python (server and tagger), on the test function:

```python
@pytest.mark.scenario("sources > Device login > Login expired")
async def test_device_login_expired(...): ...
```

A long name may be split into adjacent string literals. The marker stands on test functions
only, not in `pytestmark`, on classes or in `pytest.param`.

TypeScript (Vitest and Playwright), in comments directly above the test:

```ts
// @scenario sources > Device login > Login expired
it('offers to start again when the login is expired', ...);
```

Kotlin (the unit tests of the Android app in
`client/src-capacitor/android/app/src/test/`), in comments directly above the test; only other
annotations may stand between the comment and `fun`:

```kotlin
// @scenario playback > Playback on this device > Network gone for long
@Test
fun `stays paused where it stopped when the network returns too late`() { ... }
```

They count as tests of the client.

A test may name several scenarios, and a scenario may have several tests.

A reference says that the test asserts what the scenario's THEN says, under the conditions of
its WHEN. If it covers only a part, leave the reference out: an honest gap is better than a wrong
reference. The tool cannot judge this; the reviews do (architect, acceptance of a change).

References are written with the implementation, before the change is archived. While a change is
open, references to the scenarios of its delta specs are valid ("pending"); only the scenarios of
the main specs need a test.

Not read: the tests of `tools/*/tests` (they prove fakes and generators, not Anthology) and the
smoke test (a shell script).

## The check

`tools/traceability/` reads the specs, the tests and the acceptance checklist. It runs no test
and needs no database:

```
cd tools/traceability
uv run traceability check
```

It compares with the merge base with `origin/main` (`--base <commit>` for another one,
`--no-base` for none). It fails on

- a reference to a scenario that does not exist;
- a scenario without a test that is not in the list of known gaps and not marked "only by hand";
- a list entry whose scenario has a test by now, is marked "only by hand" or no longer exists;
- an entry added to the list;
- headings it cannot read: the same scenario twice in one spec, `>` between spaces inside a
  heading, a `####` heading that is not a scenario, a main spec without scenarios;
- references that prove nothing: on a test that never runs (`skip` without a condition,
  `it.skip`, `it.todo`, `test.fixme`, `describe.skip`, `@Ignore`), a marker on something pytest
  does not collect, a comment that no test follows.

Tests skipped under a condition count (those for PostgreSQL only run in CI).

The report shows per spec where the scenarios are tested, the "only by hand" entries, the new
scenarios of open changes, tests that name many scenarios, and scenarios whose text changed under
the same heading: look at their tests.

### The list of known gaps

`tools/traceability/gaps.txt` holds the scenarios without a test. It may only get shorter; the
tool writes it, not a person.

```
cd tools/traceability
uv run traceability update
```

removes closed entries and carries out moves. A move is the one way to a new entry: the heading of
a listed scenario is corrected and its text stays the same (apart from white space). Correcting
the heading and changing the text of an untested scenario take two pull requests, or a test.
`uv run traceability init` creates the list once and refuses if the base already has one.

### CI

The workflow `traceability` runs on every pull request and on pushes to `main`, with the tool's
lint and tests and `openspec validate --all --strict`. Its job is named **scenario
traceability**.

The other workflows run their jobs only if a pull request changes one of their paths. They still
start on every pull request: the job `changes` compares the paths (`.github/actions/changed`), and
a last job with a stable name reports the result (`.github/actions/checks-passed`). It also passes
if there was nothing to check. A path filter on the trigger would instead leave a required check
pending and block the merge.

In the workflow `desktop` macOS comes last: its jobs start only when the Linux and the Windows
jobs have succeeded, because GitHub often has no free macOS runner. `desktop checks` is red if
they were skipped after such a failure.

The workflow `android` builds the image of `tools/android-check`, which holds Google's Android
SDK, in its job and passes it nowhere: the SDK may not be redistributed. In it run the app's unit
tests (Kotlin, on the JVM), Android's lint, ktlint and the tests of the installed app in
`client/e2e/android/` in an emulator, against the real server. Those last as long as the music they
play, 45 minutes one after the other, so each system image (API 37.2 and 35) runs them in four
parts side by side (`ANTHOLOGY_ANDROID_PART=2/4`): every part signs in, then the cases are dealt
out in turn. A case must therefore not need another one except the sign-in, the first, and the
case that signs the app out stays the last. Its job `build` also signs the release `.apk` with a
key made on the spot and inspects it, as a release does. For a tag `images` calls the workflow,
as it does `desktop`, and it builds the unsigned release `.apk` that the job `sign` signs
(`docs/releasing.md`).

Required checks for `main` (repository settings, only the maintainer can set them; without them a
red check does not prevent a merge):

- `scenario traceability`
- `server checks`
- `tagger checks`
- `client checks`
- `desktop checks`
- `android checks`
- `license checks`
- `image checks`
- `manual checks`

Require only these names, never a single job behind them such as `server-tests`.

In Dependabot's pull requests the workflow `dependabot-licenses` commits the updated
`THIRD_PARTY_LICENSES.md`. GitHub starts the checks of such a commit only after a maintainer
selects "Approve workflows to run". A dependency whose license needs a decision is not committed:
`license checks` stays red and names it.

The server suite runs on SQLite and on PostgreSQL, each split into parts that run at the same time
as jobs of their own (matrix in `server.yml`). Test files stay whole and are spread by their
number of tests (`server/tests/parts.py`), so a new file needs no entry anywhere. To run one part
locally: `uv run pytest --part 1/3`.

## Coverage

CI measures the line coverage of the server (SQLite run; paths for PostgreSQL only are missing)
and of the client and shows both in the job summaries. There is no minimum, and nothing is sent
to an external service. Locally:

```
cd server && uv run pytest -m "not performance" --cov
pnpm --filter client test --coverage
```
