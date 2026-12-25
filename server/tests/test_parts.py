"""The parts of the test suite that CI runs at the same time."""

import pytest

from tests.parts import parse, part_of_files

FILES = ["a"] * 9 + ["b"] * 5 + ["c"] * 4 + ["d"] * 4 + ["e"]


def test_every_file_is_in_exactly_one_part_of_similar_size() -> None:
    parts = part_of_files(FILES, 3)
    assert parts.keys() == set(FILES)
    assert sorted(sum(parts[file] == part for file in FILES) for part in (1, 2, 3)) == [6, 8, 9]


def test_the_order_of_collection_does_not_matter() -> None:
    assert part_of_files(FILES[::-1], 3) == part_of_files(FILES, 3)


def test_one_part_is_everything() -> None:
    assert set(part_of_files(FILES, 1).values()) == {1}


def test_a_part_is_read() -> None:
    assert parse("2/3") == (2, 3)


@pytest.mark.parametrize("value", ["", "0/3", "4/3", "1/0", "1", "a/b", "1/3/5"])
def test_an_unknown_part_is_refused(value: str) -> None:
    with pytest.raises(ValueError, match="not a part"):
        parse(value)
