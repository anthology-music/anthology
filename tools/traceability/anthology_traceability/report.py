"""The report of the check as Markdown, for the terminal and the summary of the CI job."""

from anthology_traceability.base import Base
from anthology_traceability.check import State, changed_texts, moves, spec_of
from anthology_traceability.references import (
    BY_HAND,
    CLIENT,
    E2E,
    ONLY_BY_HAND,
    SERVER,
    TAGGER,
)

PLACES = (SERVER, TAGGER, CLIENT, E2E, BY_HAND)
MANY_SCENARIOS = 3


def _tests_of(state: State, key: str) -> str:
    tests = [f"{r.path}:{r.line}" for r in state.references if r.key == key]
    return ", ".join(tests) if tests else "no test"


def _table(state: State) -> list[str]:
    columns = ["spec", "scenarios", "with a test", *PLACES, ONLY_BY_HAND, "gaps"]
    lines = [f"| {' | '.join(columns)} |", f"|---|{'---:|' * (len(columns) - 1)}"]
    main = state.specs.main.keys()
    places = {p: {r.key for r in state.references if r.place == p} for p in PLACES}
    rows = [
        main,
        state.keys(automated=True),
        *(places[p] for p in PLACES),
        state.keys(only_by_hand=True),
        state.open_gaps,
    ]
    totals = [0] * len(rows)
    for spec in sorted({s.spec for s in state.specs.main.values()}):
        counts = [sum(1 for key in keys & main if spec_of(key) == spec) for keys in rows]
        totals = [a + b for a, b in zip(totals, counts, strict=True)]
        lines.append(f"| {spec} | {' | '.join(map(str, counts))} |")
    lines.append(f"| **total** | {' | '.join(map(str, totals))} |")
    return lines


def _section(title: str, items: list[str]) -> list[str]:
    return ["", f"### {title}", "", *(f"- {item}" for item in items)] if items else []


def render(state: State, base: Base | None) -> str:
    lines = ["## Scenario traceability", "", *_table(state)]

    lines += _section(
        "Only by hand",
        [f"{r.key} – {r.test}" for r in state.references if r.place == ONLY_BY_HAND],
    )
    pending = state.specs.pending
    lines += _section(
        "References to scenarios of open changes (pending)",
        sorted({f"{r.key} ({r.path}:{r.line})" for r in state.references if r.key in pending}),
    )
    referenced = {r.key for r in state.references}
    changes = []
    for change, scenarios in sorted(state.specs.new.items()):
        if scenarios:
            done = len(referenced & scenarios.keys())
            changes.append(
                f"{change}: {len(scenarios)} new scenarios, {done} with a reference,"
                f" {len(scenarios) - done} without"
            )
    lines += _section("Open changes", changes)

    by_test: dict[tuple[str, int, str], set[str]] = {}
    for r in state.references:
        if r.place not in (BY_HAND, ONLY_BY_HAND):
            by_test.setdefault((r.path, r.line, r.test), set()).add(r.key)
    lines += _section(
        f"Tests that name {MANY_SCENARIOS} or more scenarios",
        [
            f"{path}:{line} ({test}): {len(keys)}"
            for (path, line, test), keys in sorted(by_test.items())
            if len(keys) >= MANY_SCENARIOS
        ],
    )

    if base is not None:
        lines += _section(
            "Text changed under the same heading: check the tests",
            [f"{s.key}: {_tests_of(state, s.key)}" for s in changed_texts(state, base)],
        )
        if base.gaps is not None:
            lines += _section(
                "Moved entries of the list of known gaps",
                [f"{old} -> {new}" for new, old in sorted(moves(state, base).items())],
            )
    return "\n".join(lines) + "\n"
