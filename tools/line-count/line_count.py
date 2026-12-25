# /// script
# requires-python = ">=3.12"
# dependencies = ["pygount==3.2.0"]  # BSD-3-Clause, used only by this script
# ///
"""Writes the lines of code per programming language into README.md.

Run it before a pull request and commit the result: ``uv run tools/line-count/line_count.py``.
It counts the files known to git, so stage new files first. Blank lines, comments and
docstrings do not count; neither do documentation, configuration, lockfiles and generated code.
"""

import subprocess
from collections import defaultdict
from pathlib import Path

from pygount import SourceAnalysis

ROOT = Path(__file__).resolve().parents[2]
README = ROOT / "README.md"
START, END = "<!-- line-count:start -->\n", "<!-- line-count:end -->"

LANGUAGES = {
    ".py": "Python",
    ".ts": "TypeScript",
    ".mts": "TypeScript",
    ".vue": "Vue",
    ".js": "JavaScript",
    ".mjs": "JavaScript",
    ".css": "CSS",
    ".html": "HTML",
    ".sh": "Shell",
    ".rs": "Rust",
}
# Mockups, and types generated from the server's API.
EXCLUDED = ("docs/", "packages/api-types/src/")
TEST_FOLDERS = {"tests", "test", "e2e", "walkthrough"}


def tracked_files() -> list[str]:
    output = subprocess.run(
        ["git", "ls-files", "-z"],  # noqa: S607
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return [name for name in output.split("\0") if name]


def count() -> dict[str, list[int]]:
    """Files, lines of code and those in tests per language."""
    totals: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    for name in tracked_files():
        path = ROOT / name
        language = LANGUAGES.get(path.suffix)
        if language is None or name.startswith(EXCLUDED) or not path.is_file():
            continue
        with path.open("rb") as file:
            # pygount knows .ts, but not .mts.
            known = str(path).removesuffix(".mts") + ".ts" if path.suffix == ".mts" else str(path)
            analysis = SourceAnalysis.from_file(
                known, "anthology", encoding="utf-8", generated_regexes=[], file_handle=file
            )
        if analysis.state.name not in ("analyzed", "empty"):
            raise SystemExit(f"{name} cannot be counted: {analysis.state.name}")
        row = totals[language]
        row[0] += 1
        row[1] += analysis.code_count
        if TEST_FOLDERS.intersection(Path(name).parts[:-1]):
            row[2] += analysis.code_count
    return totals


def table(totals: dict[str, list[int]]) -> str:
    rows = sorted(totals.items(), key=lambda item: (-item[1][1], item[0]))
    total = [sum(row[index] for _, row in rows) for index in range(3)]
    lines = ["| Language | Files | Lines of code | of these in tests |", "|---|---:|---:|---:|"]
    lines += [f"| {name} | {a:,} | {b:,} | {c:,} |" for name, (a, b, c) in rows]
    lines.append("| **Total** | " + " | ".join(f"**{value:,}**" for value in total) + " |")
    return "\n".join(lines) + "\n"


def main() -> None:
    text = README.read_text(encoding="utf-8")
    before, rest = text.split(START)
    _, after = rest.split(END)
    result = table(count())
    README.write_text(before + START + result + END + after, encoding="utf-8")
    print(result, end="")


if __name__ == "__main__":
    main()
