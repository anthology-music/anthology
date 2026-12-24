"""Compares specs, references, the list of known gaps and the base."""

from dataclasses import dataclass, field
from difflib import get_close_matches
from pathlib import Path

from anthology_traceability.base import GAPS, Base, parse_gaps
from anthology_traceability.problems import Problem
from anthology_traceability.references import BY_HAND, ONLY_BY_HAND, Reference, read_references
from anthology_traceability.specs import SEPARATOR, Scenario, Specs, read_specs


@dataclass
class State:
    specs: Specs
    references: list[Reference]
    gaps: set[str] | None  # the list of known gaps; None if there is no file
    problems: list[Problem] = field(default_factory=list)

    def keys(self, *, automated: bool = False, only_by_hand: bool = False) -> set[str]:
        keys: set[str] = set()
        for reference in self.references:
            if automated and reference.place not in (BY_HAND, ONLY_BY_HAND):
                keys.add(reference.key)
            if only_by_hand and reference.place == ONLY_BY_HAND:
                keys.add(reference.key)
        return keys

    @property
    def open_gaps(self) -> set[str]:
        """Scenarios of the main specs that no automated test names and that need one."""
        return self.specs.main.keys() - self.keys(automated=True, only_by_hand=True)


def read_state(root: Path) -> State:
    specs = read_specs(root)
    references, problems = read_references(root)
    gaps = None
    listed: list[str] = []
    if (file := root / GAPS).is_file():
        content = file.read_text("utf-8")
        gaps = parse_gaps(content)
        listed = [line.strip() for line in content.splitlines()]
    state = State(specs, references, gaps, specs.problems + problems)
    seen: set[str] = set()
    for number, key in enumerate(listed, start=1):
        if key and key in seen:
            state.problems.append(Problem(GAPS, number, f"listed twice: {key}"))
        seen.add(key)
    return state


def moves(state: State, base: Base) -> dict[str, str]:
    """New gaps that only move an entry of the base list: {new key: old key}.

    A heading may be corrected without a test: the entry of the old heading has disappeared from
    the main specs, the text is the same and the new scenario is not in the main specs of the base.
    Each old entry allows one new one. Works before and after the list is updated.
    """
    listed = state.gaps or set()
    old = [
        key
        for key in sorted(base.gaps or ())
        if key not in state.specs.main and key in base.scenarios
    ]
    found: dict[str, str] = {}
    added = state.open_gaps - (base.gaps or set())
    # Listed entries choose first, so that an unlisted scenario cannot take their partner.
    for key in sorted(added, key=lambda key: (key not in listed, key)):
        if key in base.scenarios:
            continue
        scenario = state.specs.main[key]
        for candidate in old:
            before = base.scenarios[candidate]
            if before.spec == scenario.spec and before.text == scenario.text:
                found[key] = candidate
                old.remove(candidate)
                break
    # An old entry that is still listed has not been moved yet.
    return {new: former for new, former in found.items() if new in listed or former in listed}


def _closest(key: str, known: list[str]) -> str:
    match = get_close_matches(key, known, n=1, cutoff=0)
    return f"; closest existing scenario: {match[0]}" if match else ""


def check(state: State, base: Base | None) -> list[Problem]:
    problems = list(state.problems)
    main = state.specs.main
    known = sorted(main.keys() | state.specs.pending)
    for reference in state.references:
        if reference.key not in known:
            problems.append(
                Problem(
                    reference.path,
                    reference.line,
                    f"unknown scenario: {reference.key}{_closest(reference.key, known)}",
                )
            )

    automated = state.keys(automated=True)
    by_hand = state.keys(only_by_hand=True)
    listed = state.gaps or set()
    if state.gaps is None:
        problems.append(Problem(GAPS, 0, 'missing; create it with "traceability init"'))
    else:
        for key in sorted(state.open_gaps - listed):
            scenario = main[key]
            problems.append(
                Problem(
                    scenario.path,
                    scenario.line,
                    f"scenario without a test: {key} (name it in a test, or add an"
                    ' "Only by hand" entry to the acceptance checklist; for a corrected heading'
                    ' run "traceability update")',
                )
            )
    for key in sorted(listed):
        if key not in main:
            reason = "no longer exists"
        elif key in automated:
            reason = "has a test by now"
        elif key in by_hand:
            reason = 'is marked "only by hand"'
        else:
            continue
        problems.append(Problem(GAPS, 0, f'entry {reason}, run "traceability update": {key}'))

    if base is not None and base.gaps is not None:
        allowed = moves(state, base)
        for key in sorted(listed - base.gaps - allowed.keys()):
            problems.append(
                Problem(
                    GAPS,
                    0,
                    f"entry added, the list may only get shorter: {key} (the scenario needs a"
                    " test)",
                )
            )
    return problems


def changed_texts(state: State, base: Base) -> list[Scenario]:
    """Scenarios whose text differs from the base while their heading is the same."""
    return [
        scenario
        for key, scenario in sorted(state.specs.main.items())
        if key in base.scenarios and base.scenarios[key].text != scenario.text
    ]


class ListError(Exception):
    pass


def _write(root: Path, keys: set[str]) -> None:
    (root / GAPS).parent.mkdir(parents=True, exist_ok=True)
    (root / GAPS).write_text("".join(f"{key}\n" for key in sorted(keys)), "utf-8")


def create_list(root: Path, base: Base) -> int:
    if base.gaps is not None:
        raise ListError("the base already has a list; it may only get shorter")
    state = read_state(root)
    if state.problems:
        raise ListError("\n".join(map(str, state.problems)))
    _write(root, state.open_gaps)
    return len(state.open_gaps)


def update_list(root: Path, base: Base) -> tuple[list[str], dict[str, str]]:
    """Removes closed entries and carries out moves; adds no other entry."""
    state = read_state(root)
    if state.gaps is None:
        raise ListError('there is no list; create it with "traceability init"')
    moved = moves(state, base)
    kept = state.gaps & state.open_gaps
    removed = sorted(state.gaps - kept - set(moved.values()))
    _write(root, kept | moved.keys())
    return removed, moved


def spec_of(key: str) -> str:
    return key.split(SEPARATOR, 1)[0]
