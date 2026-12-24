"""The state the current one is compared with, read from Git."""

import subprocess
from dataclasses import dataclass
from pathlib import Path

from anthology_traceability.specs import Scenario, parse_spec

GAPS = "tools/traceability/gaps.txt"
MAIN_BRANCH = "origin/main"


class BaseError(Exception):
    """The base cannot be resolved; comparing with nothing would hide new gaps."""


@dataclass
class Base:
    revision: str
    scenarios: dict[str, Scenario]
    gaps: set[str] | None  # None: the base commit has no list yet


def _git(root: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(root), *arguments], capture_output=True, text=True, encoding="utf-8"
    )
    if result.returncode != 0:
        raise BaseError(f"git {' '.join(arguments)} failed: {result.stderr.strip()}")
    return result.stdout


def read_base(root: Path, revision: str | None) -> Base:
    """The base `revision`, or the merge base with the main branch."""
    if revision is None:
        revision = _git(root, "merge-base", "HEAD", MAIN_BRANCH).strip()
    commit = _git(root, "rev-parse", "--verify", f"{revision}^{{commit}}").strip()

    scenarios: dict[str, Scenario] = {}
    for path in _git(root, "ls-tree", "-r", "--name-only", commit, "openspec/specs/").splitlines():
        if not path.endswith("/spec.md"):
            continue
        found, _, _ = parse_spec(_git(root, "show", f"{commit}:{path}"), path.split("/")[-2], path)
        scenarios |= {scenario.key: scenario for scenario in found}

    gaps = None
    if _git(root, "ls-tree", "--name-only", commit, "--", GAPS).strip():
        gaps = parse_gaps(_git(root, "show", f"{commit}:{GAPS}"))
    return Base(commit, scenarios, gaps)


def parse_gaps(content: str) -> set[str]:
    return {line.strip() for line in content.splitlines() if line.strip()}
