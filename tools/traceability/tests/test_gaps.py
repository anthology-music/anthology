"""The list of known gaps only gets shorter."""

import pytest

from anthology_traceability.base import BaseError, read_base
from anthology_traceability.check import ListError, check, create_list, read_state, update_list
from anthology_traceability.cli import main
from anthology_traceability.report import render
from conftest import spec

A, B, C = "demo > R > A", "demo > R > B", "demo > R > C"
AB = spec(("R", {"A": "text a", "B": "text b"}))


@pytest.fixture
def base(repository) -> str:
    """Main has A with a test and B as a known gap."""
    repository.spec(AB)
    repository.python(A)
    repository.gaps(B)
    return repository.commit()


def update(repository, base):
    return update_list(repository.root, read_base(repository.root, base))


def errors(repository, base) -> str:
    return "\n".join(repository.problems(base))


def test_nothing_changed(repository, base):
    assert repository.problems(base) == []


def test_a_new_gap(repository, base):
    repository.spec(spec(("R", {"A": "text a", "B": "text b", "C": "text c"})))
    assert f"scenario without a test: {C}" in errors(repository, base)
    repository.gaps(B, C)
    assert f"entry added, the list may only get shorter: {C}" in errors(repository, base)


def test_a_closed_gap_that_is_still_listed(repository, base):
    repository.python(A, B)
    assert f'entry has a test by now, run "traceability update": {B}' in errors(repository, base)
    assert update(repository, base) == ([B], {})
    assert repository.listed() == []
    assert repository.problems(base) == []


def test_a_gap_that_is_now_only_checked_by_hand(repository, base):
    repository.write("docs/acceptance/checklist.md", f"Only by hand: {B} – hardware\n")
    assert 'marked "only by hand"' in errors(repository, base)
    update(repository, base)
    assert repository.problems(base) == []


def test_a_removed_scenario(repository, base):
    repository.spec(spec(("R", {"A": "text a"})))
    assert f'entry no longer exists, run "traceability update": {B}' in errors(repository, base)
    update(repository, base)
    assert repository.problems(base) == []


@pytest.mark.parametrize(
    ("requirement", "name"),
    [("Renamed", "B"), ("R", "Corrected heading")],
    ids=["renamed requirement", "renamed scenario"],
)
def test_a_corrected_heading_moves_its_entry(repository, base, requirement, name):
    new = f"demo > {requirement} > {name}"
    renamed = spec((requirement, {name: "  text   b"}))
    repository.spec(spec(("R", {"A": "text a"})) + renamed.split("## Requirements")[1])
    assert "without a test" in errors(repository, base)

    assert update(repository, base) == ([], {new: B})

    assert repository.listed() == [new]
    assert repository.problems(base) == []
    loaded = read_base(repository.root, base)
    assert f"{B} -> {new}" in render(read_state(repository.root), loaded)


def test_a_scenario_replaced_by_other_text(repository, base):
    repository.spec(spec(("R", {"A": "text a", "C": "something else"})))
    assert update(repository, base) == ([B], {})
    assert repository.listed() == []
    assert "without a test" in errors(repository, base)
    repository.gaps(C)
    assert "entry added" in errors(repository, base)


def test_one_removed_entry_allows_only_one_new_one(repository, base):
    repository.spec(spec(("R", {"A": "text a", "C": "text b", "D": "text b"})))
    repository.gaps(C, "demo > R > D")
    assert errors(repository, base).count("entry added") == 1


def test_a_move_does_not_cross_specs(repository, base):
    repository.spec(spec(("R", {"A": "text a"})))
    repository.spec(spec(("R", {"B": "text b"})), "other")
    repository.gaps("other > R > B")
    assert "entry added" in errors(repository, base)


def test_a_reference_removed_next_to_a_removed_gap(repository, base):
    # A loses its test while the gap B disappears: the list keeps its length.
    repository.spec(spec(("R", {"A": "text a"})))
    repository.python()
    repository.gaps(A)
    assert f"entry added, the list may only get shorter: {A}" in errors(repository, base)
    assert update(repository, base) == ([], {})  # no move: A is not new
    assert "entry added" in errors(repository, base)


def test_a_reference_removed_is_not_added_by_update(repository, base):
    repository.python()
    update(repository, base)
    assert repository.listed() == [B]
    assert f"scenario without a test: {A}" in errors(repository, base)


def test_a_changed_text_under_the_same_heading_is_reported_but_passes(repository, base):
    repository.spec(spec(("R", {"A": "another text a", "B": "text b"})))
    assert repository.problems(base) == []
    report = render(read_state(repository.root), read_base(repository.root, base))
    assert f"- {A}: server/tests/test_demo.py:5" in report


def test_open_changes_are_counted(repository, base):
    repository.delta(
        "## ADDED Requirements\n### Requirement: More\n#### Scenario: X\nx\n#### Scenario: Y\ny\n"
    )
    repository.python(A, "demo > More > X")
    report = render(read_state(repository.root), None)
    assert "next: 2 new scenarios, 1 with a reference, 1 without" in report
    assert "pending" in report


def test_tests_that_name_many_scenarios_are_shown(repository):
    repository.spec(spec(("R", {"A": "a", "B": "b", "C": "c"})))
    repository.write(
        "client/test/x.test.ts",
        "".join(f"// @scenario demo > R > {n}\n" for n in "ABC") + "it('all', () => {});\n",
    )
    assert "client/test/x.test.ts:4 (all): 3" in render(read_state(repository.root), None)


# The base


def test_a_missing_base_is_an_error(repository, base):
    with pytest.raises(BaseError):
        read_base(repository.root, "0" * 40)
    with pytest.raises(BaseError):
        read_base(repository.root, None)  # no origin/main


def test_the_command_fails_on_a_missing_base(repository, base, capsys):
    assert main(["check", "--root", str(repository.root), "--base", "nowhere"]) == 1
    assert "failed" in capsys.readouterr().err
    assert main(["check", "--root", str(repository.root), "--no-base"]) == 0


def test_the_first_introduction(repository):
    repository.spec(AB)
    repository.python(A)
    first = repository.commit()
    assert create_list(repository.root, read_base(repository.root, first)) == 1
    assert repository.listed() == [B]
    assert repository.problems(first) == []


def test_a_list_is_not_created_twice(repository, base):
    with pytest.raises(ListError):
        create_list(repository.root, read_base(repository.root, base))


def test_a_missing_list_is_an_error(repository, base):
    (repository.root / "tools/traceability/gaps.txt").unlink()
    assert "missing" in errors(repository, base)


def test_a_branch_behind_its_base(repository, base):
    repository.git("checkout", "-q", "-b", "feature")
    repository.write("README.md", "work")
    repository.commit()
    repository.git("checkout", "-q", "main")
    repository.python(A, B)  # main closes the gap meanwhile
    repository.gaps()
    repository.commit()
    repository.git("update-ref", "refs/remotes/origin/main", "main")
    repository.git("checkout", "-q", "feature")

    loaded = read_base(repository.root, None)

    assert loaded.revision == base
    assert check(read_state(repository.root), loaded) == []
    # Against the tip of main the old list would look longer.
    assert "entry added" in errors(repository, "main")


def test_the_summary_file(repository, base, tmp_path):
    summary = tmp_path / "summary.md"
    arguments = ["check", "--root", str(repository.root), "--base", base]
    assert main([*arguments, "--summary", str(summary)]) == 0
    assert "| demo | 2 | 1 |" in summary.read_text("utf-8")
