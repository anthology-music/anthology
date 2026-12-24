# Tasks

Start after `source-device-login` is merged.

## 1. Tool

- [x] 1.1 `tools/traceability/` with its own `pyproject.toml` and `uv.lock`: read scenarios of main specs and open changes, Python markers, TypeScript comments and the two notations of the acceptance checklist; verify with tests on generated files for every error of design decision 2, pending scenarios, the four kinds of delta sections, split string literals, `it.each`, nested `describe`, conditional skips and an "only by hand" entry without a reason
- [x] 1.2 Report, list of known gaps, command for closed entries and comparison with the base; verify with tests for a new gap, a closed gap that is still listed, a removed scenario, a renamed requirement, a renamed scenario, a scenario replaced by other text (fails), a reference removed next to a removed gap (fails), a changed text under the same heading, a missing base, the first introduction and a branch behind its base

## 2. Levels and first references

- [x] 2.1 `docs/testing.md` with levels, notation and limits (references are written with the implementation, before archiving); commands, layout and rules in `AGENTS.md`, `server/AGENTS.md` and `client/AGENTS.md`; the step in `CLAUDE.md` and in `.claude/agents/solution-architect.md` and `fullstack-engineer.md`; verify that every command runs as written
- [x] 2.2 Register the marker `scenario` in the server and tagger projects; add references in `sources` and `jobs` where an existing test already proves the scenario; verify that every other scenario of both specs is listed in the pull request with its reason (no test, or not implemented)
- [x] 2.3 Generate `gaps.txt` for all scenarios without a reference; verify that the check passes, and fails after removing one reference

## 3. CI and coverage

- [x] 3.1 Workflow `traceability.yml` (design decision 7) with the report as summary; verify with a run of this pull request, and with a temporary pull request against its branch that adds a gap and fails
- [x] 3.2 Coverage of server and client in the job summaries, its output ignored by Git and Prettier; check the licenses of the new development dependencies and their transitive packages by hand and record the result in the pull request; verify that the jobs stay within their time limits

## 4. Acceptance

- [x] 4.1 `docs/acceptance/checklist.md` with the checks that need real devices or services, a template for results, and the steps before the tag and after the release in `docs/releasing.md`; verify that the tool accepts its references

## 5. Integration

- [x] 5.1 Run all checks and `openspec validate --all --strict`; update `docs/agent-notes.md`; verify that all pass
