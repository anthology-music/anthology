"""Reads the scenarios of the main specs and of the delta specs of open changes."""

import re
from dataclasses import dataclass, field
from pathlib import Path

from anthology_traceability.problems import Problem

SEPARATOR = " > "
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
RENAME = re.compile(r"^\s*-?\s*(FROM|TO):\s*`?###\s+Requirement:\s*(.*?)`?\s*$")


@dataclass
class Scenario:
    spec: str
    requirement: str
    name: str
    path: str
    line: int
    body: list[str] = field(default_factory=list)

    @property
    def key(self) -> str:
        return SEPARATOR.join((self.spec, self.requirement, self.name))

    @property
    def text(self) -> str:
        """The text below the heading, without differences in white space."""
        return " ".join(" ".join(self.body).split())


@dataclass
class Rename:
    spec: str
    old: str
    new: str


def parse_spec(
    content: str, spec: str, path: str, *, delta: bool = False
) -> tuple[list[Scenario], list[Rename], list[Problem]]:
    """Scenarios and renamed requirements of one spec file.

    In a delta spec only the scenarios below ADDED and MODIFIED count.
    """
    scenarios: list[Scenario] = []
    renames: list[Rename] = []
    problems: list[Problem] = []
    seen: dict[str, int] = {}
    section = ""
    requirement: str | None = None
    current: Scenario | None = None
    renamed_from: str | None = None
    fenced = False

    for number, line in enumerate(content.splitlines(), start=1):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        heading = None if fenced else HEADING.match(line)
        if heading is None:
            if current is not None:
                current.body.append(line)
            if delta and not fenced and section == "RENAMED" and (found := RENAME.match(line)):
                if found[1] == "FROM":
                    renamed_from = found[2]
                elif renamed_from is not None:
                    renames.append(Rename(spec, renamed_from, found[2]))
                    renamed_from = None
            continue

        level, title = len(heading[1]), heading[2]
        if level <= 4:
            current = None
        if level <= 2:
            requirement = None
            section = title.removesuffix(" Requirements") if level == 2 else ""
        elif level == 3:
            requirement = None
            if title.startswith("Requirement:"):
                requirement = title.removeprefix("Requirement:").strip()
                if SEPARATOR in requirement:
                    problems.append(Problem(path, number, f'"{SEPARATOR}" inside a heading'))
        elif level == 4:
            if not title.startswith("Scenario:") or not title.removeprefix("Scenario:").strip():
                problems.append(
                    Problem(path, number, f'"####" heading that is not a scenario: {title}')
                )
                continue
            if requirement is None:
                problems.append(Problem(path, number, "scenario outside of a requirement"))
                continue
            name = title.removeprefix("Scenario:").strip()
            if SEPARATOR in name:
                problems.append(Problem(path, number, f'"{SEPARATOR}" inside a heading'))
            found_scenario = Scenario(spec, requirement, name, path, number)
            if found_scenario.key in seen:
                problems.append(
                    Problem(
                        path,
                        number,
                        f"scenario heading used twice (first in line {seen[found_scenario.key]}):"
                        f" {found_scenario.key}",
                    )
                )
                continue
            seen[found_scenario.key] = number
            current = found_scenario
            if not delta or section in ("ADDED", "MODIFIED"):
                scenarios.append(found_scenario)

    return scenarios, renames, problems


@dataclass
class Specs:
    main: dict[str, Scenario]
    # Scenarios of each open change that are not in the main specs.
    new: dict[str, dict[str, Scenario]]
    # Keys under the new name of a requirement that an open change renames.
    aliases: set[str]
    problems: list[Problem]

    @property
    def pending(self) -> set[str]:
        """Keys that are known only through an open change."""
        keys = {key for scenarios in self.new.values() for key in scenarios}
        return (keys | self.aliases) - self.main.keys()


def read_specs(root: Path) -> Specs:
    main: dict[str, Scenario] = {}
    problems: list[Problem] = []
    for file in sorted(root.glob("openspec/specs/*/spec.md")):
        path = file.relative_to(root).as_posix()
        scenarios, _, found = parse_spec(file.read_text("utf-8"), file.parent.name, path)
        problems += found
        if not scenarios:
            problems.append(Problem(path, 0, "spec without scenarios"))
        main |= {scenario.key: scenario for scenario in scenarios}

    new: dict[str, dict[str, Scenario]] = {}
    renames: list[Rename] = []
    for file in sorted(root.glob("openspec/changes/*/specs/*/spec.md")):
        change = file.parents[2].name
        if change == "archive":
            continue
        path = file.relative_to(root).as_posix()
        scenarios, renamed, found = parse_spec(
            file.read_text("utf-8"), file.parent.name, path, delta=True
        )
        problems += found
        renames += renamed
        added = {s.key: s for s in scenarios if s.key not in main}
        new.setdefault(change, {}).update(added)

    aliases = {
        SEPARATOR.join((rename.spec, rename.new, scenario.name))
        for rename in renames
        for scenario in main.values()
        if scenario.spec == rename.spec and scenario.requirement == rename.old
    }
    return Specs(main, new, aliases, problems)
