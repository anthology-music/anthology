"""Small generated repositories: specs, tests, checklist, list of known gaps and Git history."""

import subprocess
from pathlib import Path

import pytest

from anthology_traceability.base import GAPS, read_base
from anthology_traceability.check import check, read_state


def spec(*requirements: tuple[str, dict[str, str]]) -> str:
    """A main spec from (requirement, {scenario: text}) pairs."""
    lines = ["# x Specification", "", "## Requirements", ""]
    for requirement, scenarios in requirements:
        lines += [f"### Requirement: {requirement}", "The system SHALL.", ""]
        for name, text in scenarios.items():
            lines += [f"#### Scenario: {name}", text, ""]
    return "\n".join(lines)


class Repository:
    def __init__(self, root: Path) -> None:
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        self.git("init", "-q", "-b", "main")

    def git(self, *arguments: str) -> str:
        command = ["git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@t"]
        return subprocess.run(
            [*command, "-c", "commit.gpgsign=false", *arguments],
            check=True,
            capture_output=True,
            text=True,
        ).stdout

    def write(self, path: str, content: str) -> None:
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content, "utf-8")

    def spec(self, content: str, name: str = "demo") -> None:
        self.write(f"openspec/specs/{name}/spec.md", content)

    def delta(self, content: str, change: str = "next", name: str = "demo") -> None:
        self.write(f"openspec/changes/{change}/specs/{name}/spec.md", content)

    def python(self, *keys: str, path: str = "server/tests/test_demo.py") -> None:
        content = "import pytest\n"
        for number, key in enumerate(keys):
            content += f"\n\n@pytest.mark.scenario({key!r})\ndef test_{number}():\n    pass\n"
        self.write(path, content)

    def gaps(self, *keys: str) -> None:
        self.write(GAPS, "".join(f"{key}\n" for key in keys))

    def listed(self) -> list[str]:
        return (self.root / GAPS).read_text("utf-8").splitlines()

    def commit(self, message: str = "state") -> str:
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)
        return self.git("rev-parse", "HEAD").strip()

    def problems(self, base: str | None = None) -> list[str]:
        """The errors of the check; without a base commit, as on a push to main."""
        state = read_state(self.root)
        return [str(p) for p in check(state, read_base(self.root, base) if base else None)]


@pytest.fixture
def repository(tmp_path: Path) -> Repository:
    return Repository(tmp_path / "repository")
