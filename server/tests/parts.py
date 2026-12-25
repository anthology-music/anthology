"""Splitting the test suite into parts that run at the same time (``pytest --part 1/3``)."""

import re
from collections import Counter
from collections.abc import Sequence


def parse(value: str) -> tuple[int, int]:
    """``1/3`` as (1, 3)."""
    match = re.fullmatch(r"([1-9]\d*)/([1-9]\d*)", value)
    if match is None or int(match[1]) > int(match[2]):
        raise ValueError(f"not a part: {value!r} (expected e.g. 1/3)")
    return int(match[1]), int(match[2])


def part_of_files(files: Sequence[str], parts: int) -> dict[str, int]:
    """The part (from 1) of every file, given the file of each collected test. Files stay whole
    and go, the largest first, to the part with the fewest tests so far; the result depends only
    on what was collected, so the parts together are always the whole suite."""
    counts = Counter(files)
    sizes = [0] * parts
    result: dict[str, int] = {}
    for file in sorted(counts, key=lambda file: (-counts[file], file)):
        smallest = sizes.index(min(sizes))
        sizes[smallest] += counts[file]
        result[file] = smallest + 1
    return result
