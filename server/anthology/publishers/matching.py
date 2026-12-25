"""Which products found at a publisher are editions of a work (spec: publishers, Matching
products): pure functions on the values of both sides.

Identifiers confirm a product; without one the titles have to agree. Persons named on both
sides must not contradict each other either way, and an original without an arranger never
takes a product that is an arrangement.
"""

import difflib
import hashlib
import json
import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from anthology.publishers.adapters import normalize
from anthology.publishers.adapters.base import Hit, Query
from anthology.quality_analysis.models import Confidence
from anthology.search.normalize import fold
from anthology.works.keys import first_name_first, without_brackets
from anthology.works.models import WorkType

SIMILARITY = 0.9
# Dropped at the start of a title.
ARTICLES = frozenset({"a", "an", "the", "der", "die", "das", "den", "dem", "ein", "eine", "einen"})
# What a page writes instead of a name.
NO_NAMES = frozenset(
    {
        "traditional",
        "trad",
        "traditionell",
        "volksweise",
        "anonymous",
        "anon",
        "anonym",
        "anonymus",
        "various",
        "various artists",
        "various composers",
        "diverse",
        "verschiedene",
    }
)


# Parts of a last name that stand before it.
PARTICLES = frozenset({"da", "de", "del", "den", "der", "di", "du", "la", "le", "van", "von"})


@dataclass(frozen=True)
class WorkFacts:
    """What a work is matched by; ``ismns``: of the editions linked to it."""

    type: WorkType
    title: str
    composers: Sequence[str] = ()
    arrangers: Sequence[str] = ()
    iswc: str | None = None
    ismns: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Match:
    confidence: Confidence
    # An identifier says the product is this work.
    confirmed: bool = False


def compared(text: str | None) -> str:
    """A value as it is compared to recognise a product: unlike ``fold`` it keeps the letters
    of every script, so that different titles stay different."""
    return " ".join(unicodedata.normalize("NFKC", text or "").casefold().split())


def identity(hit: Hit) -> str:
    """What a product of a catalogue file is recognised by: the order number, the ISMN, the
    title and the persons, whatever of them the row has."""
    values = [
        compared(hit.order_number),
        compared(hit.ismn),
        compared(hit.title),
        sorted(compared(name) for name in hit.composers),
        sorted(compared(name) for name in hit.arrangers),
    ]
    return hashlib.sha256(json.dumps(["catalogue", *values]).encode()).hexdigest()


def title_hash(title: str) -> str:
    """Of the title as it is compared; publications are found by it."""
    return hashlib.sha256(compared(title).encode()).hexdigest()


def _words(text: str) -> list[str]:
    """The words of ``text`` as they are compared. ``fold`` keeps only Latin letters and
    digits, so words with other letters stay as they are: dropping them would make different
    titles equal ("Вечер 2" and "Утро 2")."""
    words = []
    for word in _separated(unicodedata.normalize("NFKC", text).casefold()):
        kept = any(char.isalpha() and not fold(char) for char in word)
        words += [word] if kept else fold(word).split()
    return words or text.casefold().split()


def _separated(text: str) -> list[str]:
    """Split at everything that is no letter, digit or mark of a letter."""
    return "".join(
        char if char.isalnum() or unicodedata.category(char).startswith("M") else " "
        for char in text
    ).split()


def names(persons: Iterable[str]) -> list[str]:
    """The names that name somebody."""
    return [name for name in persons if _words(name) and " ".join(_words(name)) not in NO_NAMES]


def _name_parts(name: str) -> tuple[list[str], str]:
    """The first names and the last name."""
    *first_names, last = _words(first_name_first(name))
    return [word for word in first_names if word not in PARTICLES], last


def same_person(first: str, second: str) -> bool:
    """Equal last names, and first names that do not contradict each other (``J.``, ``Jacob``)."""
    first_names, last = _name_parts(first)
    second_names, other_last = _name_parts(second)
    return last == other_last and all(
        a == b or (len(a) == 1 and b.startswith(a)) or (len(b) == 1 and a.startswith(b))
        for a, b in zip(first_names, second_names, strict=False)
    )


def last_name(name: str) -> str | None:
    """The last name as it is compared; None for what names nobody."""
    return _name_parts(name)[1] if names([name]) else None


def agree(first: Sequence[str], second: Sequence[str]) -> bool:
    """At least one person of one side is one of the other."""
    return any(same_person(a, b) for a in first for b in second)


def _code(value: str | None) -> str:
    return re.sub(r"[^0-9a-z]", "", (value or "").casefold())


def title_words(title: str) -> list[str]:
    words = _words(without_brackets(title))
    while len(words) > 1 and words[0] in ARTICLES:
        del words[0]
    return words


def _numbers(words: Sequence[str]) -> list[int]:
    return sorted(int(number) for word in words for number in re.findall(r"\d+", word))


def similar_titles(first: str, second: str) -> bool:
    a, b = title_words(first), title_words(second)
    if not a or not b or _numbers(a) != _numbers(b):
        return False
    if a == b:
        return True
    ratio = difflib.SequenceMatcher(
        None, " ".join(sorted(a)), " ".join(sorted(b)), autojunk=False
    ).ratio()
    return ratio >= SIMILARITY


def is_plain_original(work: WorkFacts) -> bool:
    return work.type == WorkType.ORIGINAL and not names(work.arrangers)


def match(work: WorkFacts, hit: Hit) -> Match | None:
    """How ``hit`` matches ``work``; None if it does not (incomplete hits never do). What a
    language model read is never confirmed and matches with medium confidence at most: an equal
    identifier then counts as much as the titles agreeing."""
    if not hit.complete or not hit.title:
        return None
    arrangers, hit_arrangers = names(work.arrangers), names(hit.arrangers)
    composers, hit_composers = names(work.composers), names(hit.composers)
    if is_plain_original(work) and (hit_arrangers or hit.original_title):
        return None
    if arrangers and hit_arrangers and not agree(arrangers, hit_arrangers):
        return None
    # A medley's pages name its compiler or one of many composers.
    if work.type != WorkType.MEDLEY and composers and hit_composers:
        if not agree(composers, hit_composers):
            return None
    iswc = _code(work.iswc)
    ismn = normalize.ismn(hit.ismn)
    identified = (iswc and iswc == _code(hit.iswc)) or (
        ismn and ismn in {normalize.ismn(value) for value in work.ismns}
    )
    if identified:
        return (
            Match(Confidence.MEDIUM) if hit.from_model else Match(Confidence.HIGH, confirmed=True)
        )
    if not similar_titles(work.title, hit.title):
        return None
    persons_agree = (
        agree(arrangers, hit_arrangers)
        if arrangers or hit_arrangers
        else agree(composers, hit_composers)
    )
    high = (
        not hit.from_model and title_words(work.title) == title_words(hit.title) and persons_agree
    )
    return Match(Confidence.HIGH if high else Confidence.MEDIUM)


def unreadable(work: WorkFacts, hit: Hit) -> bool:
    """A hit whose product page could not be read although its title is the work's."""
    return not hit.complete and bool(hit.title) and similar_titles(work.title, hit.title)


def queries(work: WorkFacts) -> list[Query]:
    """What to search for, in turn until something is found: the title with the last name of
    the first arranger, else of the first composer; then the title alone."""
    title = without_brackets(work.title)
    persons = names(work.arrangers) or names(work.composers)
    if not persons:
        return [Query(title)]
    last = first_name_first(persons[0]).split()[-1]
    return [Query(title, last), Query(title)]
