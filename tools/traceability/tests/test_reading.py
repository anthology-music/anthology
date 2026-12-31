"""What the tool reads from specs, tests and the checklist, and what it refuses."""

import pytest

from anthology_traceability.check import read_state
from anthology_traceability.references import (
    read_checklist,
    read_kotlin,
    read_python,
    read_typescript,
)
from anthology_traceability.specs import parse_spec
from conftest import spec

ONE = spec(("Login", {"Ok": "- WHEN a THEN b"}))
KEY = "demo > Login > Ok"


def messages(found) -> list[str]:
    return [problem.message for problem in found[-1]]


def keys(found) -> list[str]:
    return [reference.key for reference in found[0]]


# Specs


def test_scenarios_have_keys_and_texts_without_white_space_differences():
    scenarios, _, problems = parse_spec(
        spec(("Login", {"Ok": "- WHEN  a\n\n- THEN b"})), "demo", "spec.md"
    )
    assert [s.key for s in scenarios] == [KEY]
    assert scenarios[0].text == "- WHEN a - THEN b"
    assert not problems


def test_the_same_name_in_two_requirements_is_fine():
    scenarios, _, problems = parse_spec(
        spec(("A", {"Restart": "x"}), ("B", {"Restart": "y"})), "demo", "spec.md"
    )
    assert len(scenarios) == 2
    assert not problems


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (spec(("A", {"X": "1"}), ("A", {"X": "2"})), "used twice"),
        (spec(("A > B", {"X": "1"})), "inside a heading"),
        (spec(("A", {"X > Y": "1"})), "inside a heading"),
        (spec(("A", {"X": "1"})) + "\n#### Example: y\n", "not a scenario"),
        ("## Requirements\n#### Scenario: lost\n", "outside of a requirement"),
    ],
)
def test_unreadable_headings(content, expected):
    _, _, problems = parse_spec(content, "demo", "spec.md")
    assert expected in problems[0].message
    assert problems[0].line > 0


def test_a_main_spec_without_scenarios_is_an_error(repository):
    repository.spec("# x\n\n## Requirements\n")
    assert "spec without scenarios" in repository.problems()[0]


def test_the_four_kinds_of_delta_sections(repository):
    repository.spec(spec(("Old name", {"Kept": "a"}), ("Gone", {"Removed": "b"})))
    repository.delta(
        "## ADDED Requirements\n### Requirement: More\n#### Scenario: Added\nx\n"
        "## MODIFIED Requirements\n### Requirement: Old name\n#### Scenario: Kept\na\n"
        "#### Scenario: Modified\ny\n"
        "## REMOVED Requirements\n### Requirement: Gone\n#### Scenario: Not known\nz\n"
        "## RENAMED Requirements\n"
        "- FROM: `### Requirement: Old name`\n- TO: `### Requirement: New name`\n"
    )
    repository.write("openspec/changes/archive/x/specs/demo/spec.md", "## ADDED\n#### no\n")
    specs = read_state(repository.root).specs
    assert not specs.problems
    assert sorted(specs.new["next"]) == ["demo > More > Added", "demo > Old name > Modified"]
    assert specs.pending == {
        "demo > More > Added",
        "demo > Old name > Modified",
        "demo > New name > Kept",
    }


def test_a_pending_scenario_is_known_and_needs_no_test(repository):
    repository.spec(ONE)
    repository.delta("## ADDED Requirements\n### Requirement: More\n#### Scenario: New\nx\n")
    repository.python(KEY, "demo > More > New")
    repository.gaps()
    assert repository.problems() == []


def test_an_unknown_reference_names_the_closest_scenario(repository):
    repository.spec(ONE)
    repository.python(KEY, "demo > Login > Okay")
    repository.gaps()
    assert repository.problems() == [
        f"server/tests/test_demo.py:10: unknown scenario: demo > Login > Okay;"
        f" closest existing scenario: {KEY}"
    ]


# Python


def python(body: str, path: str = "server/tests/test_x.py"):
    return read_python(f"import pytest\n{body}", path, "server")


def test_literals_may_be_split_and_a_test_may_name_several():
    found = python(
        '@pytest.mark.scenario(\n    "a > b > "\n    "c"\n)\n'
        '@pytest.mark.scenario("d > e > f")\nasync def test_x():\n    pass\n'
    )
    assert keys(found) == ["a > b > c", "d > e > f"]
    assert not found[1]


def test_tests_in_test_classes_count():
    found = python(
        "class TestX:\n"
        '    @pytest.mark.scenario("a > b > c")\n    def test_x(self):\n        pass\n'
    )
    assert keys(found) == ["a > b > c"]


@pytest.mark.parametrize(
    "condition",
    [
        '@pytest.mark.skipif(True, reason="x")\n',
        "",
    ],
)
def test_conditional_skips_count(condition):
    found = python(
        f'{condition}@pytest.mark.scenario("a > b > c")\n'
        "def test_x():\n    if 1:\n        pytest.skip('postgres only')\n"
    )
    assert keys(found) == ["a > b > c"]
    assert not found[1]


MARK = '@pytest.mark.scenario("a > b > c")\n'
TEST = f"{MARK}def test_x():\n    pass\n"


@pytest.mark.parametrize(
    "body",
    [
        f"@pytest.mark.skip\n{TEST}",
        f'{MARK}@pytest.mark.skip(reason="x")\ndef test_x():\n    pass\n',
        f"{MARK}def test_x():\n    pytest.skip('later')\n",
        f"pytestmark = pytest.mark.skip\n{TEST}",
        f"pytestmark = [pytest.mark.skip(reason='x')]\n{TEST}",
        f"pytest.skip('x', allow_module_level=True)\n{TEST}",
        "@pytest.mark.skip\nclass TestX:\n"
        '    @pytest.mark.scenario("a > b > c")\n    def test_x(self):\n        pass\n',
    ],
)
def test_references_on_tests_that_never_run(body):
    found = python(body)
    assert not found[0]
    assert messages(found) == ["scenario on a test that never runs (skip)"]


@pytest.mark.parametrize(
    "body",
    [
        'pytestmark = pytest.mark.scenario("a > b > c")\n',
        f"{MARK}class TestX:\n    pass\n",
        f"{MARK}def helper():\n    pass\n",
        f"{MARK}@pytest.fixture\ndef thing():\n    pass\n",
        'x = pytest.param(1, marks=pytest.mark.scenario("a > b > c"))\n',
        f"def test_x():\n    {MARK}    def test_y():\n        pass\n",
        "class Helper:\n    @pytest.mark.scenario('a > b > c')\n    def test_x(self):\n"
        "        pass\n",
    ],
)
def test_markers_on_something_pytest_does_not_collect(body):
    found = python(body)
    assert not found[0]
    assert "does not collect" in messages(found)[0]


def test_a_marker_outside_of_a_test_file_is_an_error():
    found = python(TEST, "server/tests/helpers.py")
    assert "does not collect" in messages(found)[0]


@pytest.mark.parametrize("argument", ["KEY", 'f"a > {x}"', '"a", "b"', ""])
def test_the_argument_is_one_literal_string(argument):
    found = python(f"@pytest.mark.scenario({argument})\ndef test_x():\n    pass\n")
    assert messages(found) == ["scenario marker needs one literal string"]


def test_errors_name_file_and_line():
    found = python("\n\nx = pytest.mark.scenario('a')\n")
    assert str(found[1][0]).startswith("server/tests/test_x.py:4: ")


# TypeScript


def typescript(source: str):
    return read_typescript(source, "client/test/x.test.ts", "client")


def test_comments_above_tests_in_nested_describes_and_it_each():
    found = typescript(
        "describe('a', () => {\n"
        "  describe('b', () => {\n"
        "    // @scenario a > b > one\n"
        "    // @scenario a > b > two\n"
        "    it('does', async () => {});\n"
        "    // several states, one test\n"
        "    // @scenario a > b > three\n"
        "    it.each([\n      ['x'],\n    ])('shows %s', () => {});\n"
        "  });\n"
        "});\n"
        "// @scenario a > b > four\n"
        "test('end to end', async ({ page }) => {});\n"
        "// @scenario a > b > five\n"
        "it.skipIf(isCi)('sometimes', () => {});\n"
    )
    assert keys(found) == [f"a > b > {n}" for n in ("one", "two", "three", "four", "five")]
    assert not found[1]


def test_a_conditional_skip_inside_a_test_counts():
    found = typescript(
        "// @scenario a > b > c\n"
        "test('x', async ({ browserName }) => {\n"
        "  test.skip(browserName === 'webkit', 'no audio');\n"
        "});\n"
    )
    assert keys(found) == ["a > b > c"]
    assert not found[1]


@pytest.mark.parametrize(
    "following",
    [
        "const x = 1;\n",
        "describe('x', () => {});\n",
        "test.describe('x', () => {});\n",
        "test.beforeEach(async () => {});\n",
        "\nit('x', () => {});\n",
        "/* it('x', () => {}); */\n",
        "// it('x', () => {});\nit('y', () => {});\n",
        "",
    ],
)
def test_a_comment_that_is_not_followed_by_a_test(following):
    found = typescript(f"// @scenario a > b > c\n{following}")
    assert not found[0]
    assert messages(found) == ["@scenario comment is not followed by a test"]


@pytest.mark.parametrize("test", ["it.skip('x'", "it.todo('x'", "test.fixme('x'", "test.skip('x'"])
def test_references_on_typescript_tests_that_never_run(test):
    found = typescript(f"// @scenario a > b > c\n{test}, () => {{}});\n")
    assert not found[0]
    assert "never runs" in messages(found)[0]


@pytest.mark.parametrize("group", ["describe.skip", "test.describe.fixme", "describe.todo"])
def test_a_skipped_describe_in_a_file_with_references(group):
    found = typescript(f"{group}('x', () => {{}});\n// @scenario a > b > c\nit('y', () => {{}});\n")
    assert messages(found) == ["skipped describe in a file with @scenario references"]


def test_a_skipped_describe_in_a_file_without_references_is_fine():
    assert typescript("describe.skip('x', () => {});\n") == ([], [])


@pytest.mark.parametrize(
    "source",
    [
        "// @scenario a > b > c\ntest('x', () => {\n  test.skip();\n});\n",
        "test.fixme();\n// @scenario a > b > c\ntest('x', () => {});\n",
    ],
)
def test_an_unconditional_skip_in_a_body(source):
    assert "unconditional skip" in messages(typescript(source))[0]


@pytest.mark.parametrize(
    "line",
    ["/* @scenario a > b > c */", "it('x', () => {}); // @scenario a > b > c"],
)
def test_a_reference_written_another_way_is_an_error(line):
    assert "on a line of its own" in messages(typescript(f"{line}\n"))[0]


# Checklist


def test_the_two_notations_of_the_checklist():
    references, problems = read_checklist(
        "Covers: a > b > c\n- Only by hand: a > b > d – needs a speaker\n"
        "```\nCovers: in an example\n```\n",
        "docs/acceptance/checklist.md",
    )
    assert [(r.key, r.place) for r in references] == [
        ("a > b > c", "by hand"),
        ("a > b > d", "only by hand"),
    ]
    assert not problems


@pytest.mark.parametrize(
    "line",
    [
        "Only by hand: a > b > c",
        "Only by hand: a > b > c – ",
        "Only by hand a > b > c – reason",
        "Covers a > b > c",
        "Covers:",
    ],
)
def test_an_entry_without_a_reason_or_key(line):
    references, problems = read_checklist(line, "checklist.md")
    assert not references
    assert problems[0].line == 1


def test_only_by_hand_closes_a_gap_and_covers_does_not(repository):
    repository.spec(spec(("R", {"A": "a", "B": "b"})))
    repository.write(
        "docs/acceptance/checklist.md",
        "Only by hand: demo > R > A – hardware\nCovers: demo > R > B\n",
    )
    repository.gaps()
    assert [p for p in repository.problems() if "without a test: demo > R > B" in p]
    assert not [p for p in repository.problems() if "demo > R > A" in p]


def test_tests_of_tools_are_not_read(repository):
    repository.spec(ONE)
    repository.python("demo > Login > Unknown", path="tools/fake/tests/test_fake.py")
    repository.gaps(KEY)
    assert repository.problems() == []


# Kotlin


def kotlin(source: str):
    return read_kotlin(source, "client/src-capacitor/android/app/src/test/java/XTest.kt", "client")


def test_comments_above_jvm_tests():
    found = kotlin(
        "class XTest {\n"
        "    // @scenario a > b > one\n"
        "    // @scenario a > b > two\n"
        "    @Test\n"
        "    fun `does both`() {\n"
        "    }\n"
        "\n"
        "    // @scenario a > b > three\n"
        "    @Test(expected = IllegalStateException::class)\n"
        "    fun throws() = Unit\n"
        "\n"
        '    @Suppress("unused")\n'
        "    // @scenario a > b > four\n"
        "    @org.junit.Test // slow\n"
        "    internal fun last() {}\n"
        "\n"
        "    // @scenario a > b > five\n"
        "    @Test fun `on one line`() {}\n"
        "}\n"
    )
    assert keys(found) == [f"a > b > {n}" for n in ("one", "two", "three", "four", "five")]
    assert found[0][0].test == "does both"
    assert not found[1]


@pytest.mark.parametrize(
    "following",
    [
        "private val x = 1\n",
        "class XTest {\n",
        "fun helper() {}\n",
        "@Before\nfun setUp() {}\n",
        "\n@Test\nfun x() {}\n",
        "/* @Test fun x() {} */\n",
        "// @Test\n@Test\nfun x() {}\n",
        "@Test\n\nfun x() {}\n",
        "",
    ],
)
def test_a_comment_that_is_not_followed_by_a_jvm_test(following):
    found = kotlin(f"// @scenario a > b > c\n{following}")
    assert not found[0]
    assert messages(found) == ["@scenario comment is not followed by a test"]


@pytest.mark.parametrize(
    "body",
    [
        "// @scenario a > b > c\n@Ignore\n@Test\nfun x() {}\n",
        '// @scenario a > b > c\n@Test\n@Ignore("later (flaky)")\nfun x() {}\n',
        "@org.junit.Ignore\n// @scenario a > b > c\n@Test\nfun x() {}\n",
        "// @scenario a > b > c\n@Test @Ignore fun x() {}\n",
    ],
)
def test_references_on_ignored_jvm_tests(body):
    found = kotlin(body)
    assert not found[0]
    assert messages(found) == ["@scenario on a test that never runs (@Ignore)"]


def test_an_ignored_class_in_a_file_with_references():
    found = kotlin("@Ignore\nclass XTest {\n// @scenario a > b > c\n@Test\nfun x() {}\n}\n")
    assert messages(found) == ["ignored class in a file with @scenario references"]


@pytest.mark.parametrize(
    "line",
    ["/* @scenario a > b > c */", "val x = 1 // @scenario a > b > c", "//@scenario a > b > c"],
)
def test_a_reference_written_otherwise_in_kotlin(line):
    found = kotlin(f"{line}\n")
    assert not found[0]
    assert messages(found) == ['write a reference on a line of its own as "// @scenario …"']


def test_a_raw_string_is_no_comment():
    found = kotlin('val x = """\n// @scenario a > b > c\n"""\n')
    assert found == ([], [])


def test_jvm_tests_are_read_from_the_app_s_test_folder(repository):
    repository.spec(spec(("Login", {"Ok": "x"})))
    repository.write(
        "client/src-capacitor/android/app/src/test/java/a/XTest.kt",
        "// @scenario demo > Login > Ok\n@Test\nfun x() {}\n// @scenario demo > Login > Nope\n"
        "@Test\nfun y() {}\n",
    )
    repository.gaps()
    problems = repository.problems()
    assert len(problems) == 1 and "unknown scenario: demo > Login > Nope" in problems[0]
