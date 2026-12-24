"""Command line: check, init and update."""

import argparse
import sys
from pathlib import Path

from anthology_traceability.base import BaseError, read_base
from anthology_traceability.check import (
    ListError,
    check,
    create_list,
    read_state,
    update_list,
)
from anthology_traceability.report import render

REPOSITORY = Path(__file__).resolve().parents[3]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="traceability", description=__doc__)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", type=Path, default=REPOSITORY, help="the repository to read")
    common.add_argument("--base", help="compare with this commit (default: merge base with main)")
    commands = parser.add_subparsers(dest="command", required=True)
    checked = commands.add_parser("check", parents=[common], help="check and report")
    checked.add_argument(
        "--no-base", action="store_true", help="check specs, references and list only"
    )
    checked.add_argument("--summary", type=Path, help="also append the report to this file")
    commands.add_parser("init", parents=[common], help="create the list of known gaps")
    commands.add_parser("update", parents=[common], help="remove closed entries, carry out moves")
    return parser


def _check(arguments: argparse.Namespace) -> int:
    base = None if arguments.no_base else read_base(arguments.root, arguments.base)
    state = read_state(arguments.root)
    problems = check(state, base)
    report = render(state, base)
    if problems:
        report += "\n### Errors\n\n" + "".join(f"- {problem}\n" for problem in problems)
    if arguments.summary:
        with arguments.summary.open("a", encoding="utf-8") as summary:
            summary.write(report)
    print(report, end="")
    print(f"\n{len(problems)} errors" if problems else "\nNo errors.")
    return 1 if problems else 0


def main(argv: list[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    try:
        if arguments.command == "check":
            return _check(arguments)
        base = read_base(arguments.root, arguments.base)
        if arguments.command == "init":
            print(f"{create_list(arguments.root, base)} known gaps listed.")
        else:
            removed, moved = update_list(arguments.root, base)
            for key in removed:
                print(f"removed: {key}")
            for new, old in sorted(moved.items()):
                print(f"moved: {old} -> {new}")
            print(f"{len(removed)} removed, {len(moved)} moved.")
    except (BaseError, ListError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0
