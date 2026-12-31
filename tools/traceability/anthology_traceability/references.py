"""Reads which tests and which acceptance checks name which scenarios.

Test files are read, never run.
"""

import ast
import re
from dataclasses import dataclass
from pathlib import Path

from anthology_traceability.problems import Problem

SERVER = "server"
TAGGER = "tagger"
CLIENT = "client"
E2E = "end to end"
BY_HAND = "by hand"
ONLY_BY_HAND = "only by hand"

PYTHON_TESTS = {"server/tests": SERVER, "services/tagger/tests": TAGGER}
TYPESCRIPT_TESTS = {"client/test": CLIENT, "client/e2e": E2E}
# The unit tests of the Android app's native part; they count as tests of the client.
KOTLIN_TESTS = {"client/src-capacitor/android/app/src/test": CLIENT}
CHECKLIST = "docs/acceptance/checklist.md"


@dataclass(frozen=True)
class Reference:
    key: str
    place: str  # SERVER, TAGGER, CLIENT, E2E, BY_HAND or ONLY_BY_HAND
    path: str
    line: int
    test: str  # where the reference stands, for the report


# Python


def _dotted(node: ast.expr) -> str:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def _is_mark(node: ast.expr, mark: str) -> bool:
    name = _dotted(node.func if isinstance(node, ast.Call) else node)
    return name == f"mark.{mark}" or name.endswith(f".mark.{mark}")


def _skips_always(body: list[ast.stmt]) -> bool:
    """`pytest.skip(...)` as a statement of its own, not below a condition."""
    return any(
        isinstance(statement, ast.Expr)
        and isinstance(statement.value, ast.Call)
        and _dotted(statement.value.func) == "pytest.skip"
        for statement in body
    )


def _marked_skip(body: list[ast.stmt]) -> bool:
    """`pytestmark = pytest.mark.skip` or a list that contains it."""
    for statement in body:
        if isinstance(statement, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "pytestmark"
            for target in statement.targets
        ):
            value = statement.value
            marks = value.elts if isinstance(value, ast.List | ast.Tuple) else [value]
            if any(_is_mark(mark, "skip") for mark in marks):
                return True
    return False


def _collected(body: list[ast.stmt], in_test_file: bool):
    """Yields every test that pytest collects and whether it can ever run."""
    if not in_test_file:
        return
    module_skip = _marked_skip(body) or _skips_always(body)
    pending = [(body, module_skip)]
    while pending:
        statements, skipped = pending.pop()
        for node in statements:
            if isinstance(node, ast.ClassDef):
                has_init = any(
                    isinstance(s, ast.FunctionDef) and s.name == "__init__" for s in node.body
                )
                if node.name.startswith("Test") and not has_init:
                    skip = (
                        skipped
                        or any(_is_mark(d, "skip") for d in node.decorator_list)
                        or _marked_skip(node.body)
                    )
                    pending.append((node.body, skip))
            elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                if not node.name.startswith("test"):
                    continue
                runs = not (
                    skipped
                    or any(_is_mark(d, "skip") for d in node.decorator_list)
                    or _skips_always(node.body)
                )
                yield node, runs


def read_python(source: str, path: str, place: str) -> tuple[list[Reference], list[Problem]]:
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        return [], [Problem(path, error.lineno or 0, f"cannot be parsed: {error.msg}")]

    name = path.rsplit("/", 1)[-1]
    in_test_file = name.startswith("test_") or name.endswith("_test.py")
    references: list[Reference] = []
    problems: list[Problem] = []
    handled: set[int] = set()

    for function, runs in _collected(tree.body, in_test_file):
        for decorator in function.decorator_list:
            if not _is_mark(decorator, "scenario"):
                continue
            mark = decorator.func if isinstance(decorator, ast.Call) else decorator
            handled.add(id(mark))
            line = decorator.lineno
            argument = None
            if isinstance(decorator, ast.Call) and not decorator.keywords:
                if len(decorator.args) == 1 and isinstance(decorator.args[0], ast.Constant):
                    argument = decorator.args[0].value
            if not isinstance(argument, str):
                problems.append(Problem(path, line, "scenario marker needs one literal string"))
            elif not runs:
                problems.append(Problem(path, line, "scenario on a test that never runs (skip)"))
            else:
                references.append(Reference(argument, place, path, function.lineno, function.name))

    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute) or id(node) in handled:
            continue
        if _is_mark(node, "scenario"):
            problems.append(
                Problem(
                    path,
                    node.lineno,
                    "scenario marker on something pytest does not collect;"
                    " it belongs on a test function",
                )
            )
    return references, problems


# TypeScript

ANNOTATION = "// @scenario "
CHAIN = r"((?:\.[A-Za-z]+)*)"
TEST = re.compile(rf"^(?:it|test){CHAIN}\s*[(<`]")
DESCRIBE = re.compile(rf"^(?:test\.)?describe{CHAIN}\s*[(<`]")
# `test.skip(condition, …)` inside a test is a call, not the declaration of a test.
CONDITIONAL_CALL = re.compile(r"""^test\.(?:skip|fixme)\(\s*[^\s'"`]""")
BARE_SKIP = re.compile(r"^(?:await\s+)?test\.(?:skip|fixme)\(\s*(?:\)|true\b)")
TITLE = re.compile(r"""\(\s*(['"`])(.*?)\1""")
TEST_MODIFIERS = {
    "concurrent",
    "each",
    "fail",
    "fails",
    "fixme",
    "for",
    "only",
    "runIf",
    "sequential",
    "skip",
    "skipIf",
    "todo",
}
NEVER_RUNS = {"skip", "todo", "fixme"}


def _modifiers(chain: str) -> set[str]:
    return set(filter(None, chain.split(".")))


def _declaration(line: str) -> re.Match[str] | None:
    """The match if the line declares a test."""
    if CONDITIONAL_CALL.match(line) or BARE_SKIP.match(line):
        return None
    test = TEST.match(line)
    return test if test and _modifiers(test[1]) <= TEST_MODIFIERS else None


def read_typescript(source: str, path: str, place: str) -> tuple[list[Reference], list[Problem]]:
    references: list[Reference] = []
    problems: list[Problem] = []
    waiting: list[tuple[str, int]] = []  # annotations that look for their test
    current: list[Reference] = []  # references of the test whose body is being read
    skipped_describes: list[int] = []
    bare_skips: list[tuple[int, list[Reference]]] = []
    in_comment = False

    def abandon() -> None:
        for _, at in waiting:
            problems.append(Problem(path, at, "@scenario comment is not followed by a test"))
        waiting.clear()

    for number, raw in enumerate(source.splitlines(), start=1):
        line = raw.strip()
        if in_comment:
            in_comment = "*/" not in line
            continue
        if line.startswith(ANNOTATION):
            waiting.append((line.removeprefix(ANNOTATION).strip(), number))
            continue
        if "@scenario" in line and (line.startswith(("//", "/*", "*")) or "//" in line):
            problems.append(
                Problem(path, number, f'write a reference on a line of its own as "{ANNOTATION}…"')
            )
        if line.startswith("//"):
            abandon()  # maybe the test itself, commented out
            continue
        if line.startswith("/*"):
            abandon()
            in_comment = "*/" not in line
            continue

        if BARE_SKIP.match(line):
            abandon()
            bare_skips.append((number, current))
        elif test := _declaration(line):
            title = TITLE.search(line)
            current = []
            for key, at in waiting:
                if _modifiers(test[1]) & NEVER_RUNS:
                    problems.append(
                        Problem(path, at, "@scenario on a test that never runs (skip, todo, fixme)")
                    )
                else:
                    label = title[2] if title else f"line {number}"
                    current.append(Reference(key, place, path, number, label))
            references += current
            waiting.clear()
        else:
            abandon()
            if describe := DESCRIBE.match(line):
                current = []
                if _modifiers(describe[1]) & NEVER_RUNS:
                    skipped_describes.append(number)
    abandon()

    if references:
        for number in skipped_describes:
            problems.append(
                Problem(path, number, "skipped describe in a file with @scenario references")
            )
    for number, of_test in bare_skips:
        # Before the first test of a group, the call skips the whole group.
        if of_test or (references and not _inside_test(source, number)):
            problems.append(
                Problem(path, number, "unconditional skip of a test with @scenario references")
            )
    return references, problems


def _inside_test(source: str, number: int) -> bool:
    """Whether a test starts above the line, after the last describe."""
    for raw in reversed(source.splitlines()[: number - 1]):
        line = raw.strip()
        if DESCRIBE.match(line):
            return False
        if _declaration(line):
            return True
    return False


# Kotlin (JUnit)

# Annotations at the start of a line, each with up to one level of nested parentheses.
JVM_ANNOTATION = re.compile(r"@([\w.]+)(?:\((?:[^()]|\([^()]*\))*\))?\s*")
JVM_FUNCTION = re.compile(r"^(?:(?:public|internal|suspend|override)\s+)*fun\s+(`[^`]*`|\w+)")
JVM_CLASS = re.compile(r"^(?:(?:public|internal|open|abstract|final)\s+)*(?:class|object)\b")


def _annotations(line: str) -> tuple[list[str], str]:
    """The simple names of the annotations a line starts with, and what follows them."""
    names = []
    while found := JVM_ANNOTATION.match(line):
        names.append(found[1].rsplit(".", 1)[-1])
        line = line[found.end() :]
    return names, line


def read_kotlin(source: str, path: str, place: str) -> tuple[list[Reference], list[Problem]]:
    references: list[Reference] = []
    problems: list[Problem] = []
    waiting: list[tuple[str, int]] = []  # comments that look for their test
    annotations: list[str] = []  # of the declaration that follows
    ignored_classes: list[int] = []
    in_comment = False
    in_string = False

    def abandon() -> None:
        for _, at in waiting:
            problems.append(Problem(path, at, "@scenario comment is not followed by a test"))
        waiting.clear()

    for number, raw in enumerate(source.splitlines(), start=1):
        line = raw.strip()
        if in_comment:
            in_comment = "*/" not in line
            continue
        if in_string:
            in_string = line.count('"""') % 2 == 0
            continue
        if line.startswith(ANNOTATION):
            waiting.append((line.removeprefix(ANNOTATION).strip(), number))
            continue
        if "@scenario" in line and (line.startswith(("//", "/*", "*")) or "//" in line):
            problems.append(
                Problem(path, number, f'write a reference on a line of its own as "{ANNOTATION}…"')
            )
        if line.startswith("//"):
            abandon()  # maybe the test itself, commented out
            continue
        if line.startswith("/*"):
            abandon()
            in_comment = "*/" not in line
            continue

        names, rest = _annotations(line)
        annotations += names
        if names and (not rest or rest.startswith("//")):
            continue
        function = JVM_FUNCTION.match(rest)
        if function and "Test" in annotations:
            for key, at in waiting:
                if "Ignore" in annotations:
                    problems.append(
                        Problem(path, at, "@scenario on a test that never runs (@Ignore)")
                    )
                else:
                    label = function[1].strip("`")
                    references.append(Reference(key, place, path, number, label))
            waiting.clear()
        else:
            abandon()
            if "Ignore" in annotations and JVM_CLASS.match(rest):
                ignored_classes.append(number)
        annotations.clear()
        in_string = line.count('"""') % 2 == 1
    abandon()

    if references:
        for number in ignored_classes:
            problems.append(
                Problem(path, number, "ignored class in a file with @scenario references")
            )
    return references, problems


# Acceptance checklist


def read_checklist(source: str, path: str) -> tuple[list[Reference], list[Problem]]:
    references: list[Reference] = []
    problems: list[Problem] = []
    fenced = False
    for number, raw in enumerate(source.splitlines(), start=1):
        line = raw.strip().removeprefix("- ").strip()
        if line.startswith("```"):
            fenced = not fenced
        if fenced:
            continue
        if line.startswith("Covers"):
            key = line.removeprefix("Covers:").strip()
            if not line.startswith("Covers:") or not key:
                problems.append(Problem(path, number, 'write it as "Covers: <scenario>"'))
            else:
                references.append(Reference(key, BY_HAND, path, number, key))
        elif line.startswith("Only by hand"):
            key, separator, reason = line.removeprefix("Only by hand:").partition(" – ")
            if not line.startswith("Only by hand:") or not separator or not reason.strip():
                problems.append(
                    Problem(path, number, 'write it as "Only by hand: <scenario> – <reason>"')
                )
            else:
                references.append(
                    Reference(key.strip(), ONLY_BY_HAND, path, number, reason.strip())
                )
    return references, problems


def read_references(root: Path) -> tuple[list[Reference], list[Problem]]:
    references: list[Reference] = []
    problems: list[Problem] = []

    def add(found: tuple[list[Reference], list[Problem]]) -> None:
        references.extend(found[0])
        problems.extend(found[1])

    for reader, folders, pattern in (
        (read_python, PYTHON_TESTS, "*.py"),
        (read_typescript, TYPESCRIPT_TESTS, "*.ts"),
        (read_kotlin, KOTLIN_TESTS, "*.kt"),
    ):
        for folder, place in folders.items():
            for file in sorted((root / folder).rglob(pattern)):
                path = file.relative_to(root).as_posix()
                add(reader(file.read_text("utf-8"), path, place))
    if (checklist := root / CHECKLIST).is_file():
        add(read_checklist(checklist.read_text("utf-8"), CHECKLIST))
    return references, problems
