"""The folding of texts, against the examples the client's offline search is tested with too."""

import json
from pathlib import Path

import pytest

from anthology.search.normalize import words

EXAMPLES = json.loads(Path(__file__).with_name("search_folding.json").read_text("utf-8"))


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda example: example["text"])
def test_folding_of_the_examples(example: dict) -> None:
    assert words(example["text"]) == example["words"]
