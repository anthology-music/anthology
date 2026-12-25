"""The keys under which titles and person names are looked up (the columns
``works.title_key`` and ``persons.name_key``); pure functions.

A title is looked up without bracketed additions, a name written "Last, First" as
"First Last". Texts without latin letters or digits fold to nothing and are compared as
written.
"""

import re

from anthology.search.normalize import fold

KEY_LENGTH = 512
_BRACKETS = re.compile(r"\([^()]*\)|\[[^\[\]]*\]|\{[^{}]*\}")


def without_brackets(title: str) -> str:
    """The title without bracketed additions; unchanged if nothing else is left."""
    text, previous = title, None
    while text != previous:  # nested brackets
        previous, text = text, _BRACKETS.sub(" ", text)
    return " ".join(text.split()) or " ".join(title.split())


def first_name_first(name: str) -> str:
    """ "Haan, Jacob de" as "Jacob de Haan"."""
    parts = [part.strip() for part in name.split(",")]
    if len(parts) == 2 and all(parts):
        return f"{parts[1]} {parts[0]}"
    return name


def _key(text: str) -> str:
    return (fold(text) or " ".join(text.casefold().split()))[:KEY_LENGTH]


def title_key(title: str) -> str:
    return _key(without_brackets(title))


def name_key(name: str) -> str:
    return _key(first_name_first(name))
