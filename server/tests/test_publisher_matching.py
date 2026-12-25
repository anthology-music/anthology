"""Matching a publisher's products with a work (spec: publishers, Matching products): the rules
of the design as a table of cases, and the queries."""

import pytest

from anthology.publishers.adapters.base import Hit, Query
from anthology.publishers.matching import (
    WorkFacts,
    match,
    queries,
    same_person,
    similar_titles,
    unreadable,
)
from anthology.quality_analysis.models import Confidence
from anthology.works.models import WorkType

HIGH, MEDIUM = Confidence.HIGH, Confidence.MEDIUM


def work(kind=WorkType.ARRANGEMENT, title="Harbor Lights", **values) -> WorkFacts:
    return WorkFacts(kind, title, **values)


def arrangement(**values) -> WorkFacts:
    return work(composers=("Ada Example",), arrangers=("Ben Sample",), **values)


def hit(title="Harbor Lights", **values) -> Hit:
    return Hit(title=title, **values)


def confidence(facts: WorkFacts, found: Hit) -> Confidence | None:
    result = match(facts, found)
    return result.confidence if result else None


CASES = {
    # 1 Kind
    "original ignores an arranger": (
        work(WorkType.ORIGINAL, composers=("Ada Example",)),
        hit(arrangers=["Ben Sample"]),
        None,
    ),
    "original ignores an original title": (
        work(WorkType.ORIGINAL),
        hit(original_title="Lanterns at Sea"),
        None,
    ),
    "original with a plain product": (
        work(WorkType.ORIGINAL, composers=("Ada Example",)),
        hit(composers=["Ada Example"]),
        HIGH,
    ),
    "traditional is no arranger": (
        work(WorkType.ORIGINAL),
        hit(arrangers=["Traditional"]),
        MEDIUM,
    ),
    "original with an arranger takes arrangements": (
        work(WorkType.ORIGINAL, arrangers=("Ben Sample",)),
        hit(arrangers=["B. Sample"]),
        HIGH,
    ),
    # 2 Persons
    "another arranger": (arrangement(), hit(arrangers=["Cleo Other"]), None),
    "one of several arrangers": (arrangement(), hit(arrangers=["Cleo Other", "Ben Sample"]), HIGH),
    "another composer": (
        arrangement(),
        hit(composers=["Cleo Other"], arrangers=["Ben Sample"]),
        None,
    ),
    "medley and another composer": (
        work(WorkType.MEDLEY, composers=("Ada Example",)),
        hit(composers=["Cleo Other"]),
        MEDIUM,
    ),
    "various composers": (arrangement(), hit(composers=["Various"]), MEDIUM),
    "diverse composers": (arrangement(), hit(composers=["Diverse"]), MEDIUM),
    "anonymous arranger": (arrangement(), hit(arrangers=["Anonymus"]), MEDIUM),
    # 4 Title
    "brackets and articles": (
        work(title="The Harbor Lights (Concert Version)", arrangers=("Ben Sample",)),
        hit("Harbor Lights [Grade 3]", arrangers=["Ben Sample"]),
        HIGH,
    ),
    "almost the same title": (
        arrangement(),
        hit("Harbour Lights", arrangers=["Ben Sample"]),
        MEDIUM,
    ),
    "sorted words": (arrangement(), hit("Lights Harbor", arrangers=["Ben Sample"]), MEDIUM),
    "another title": (arrangement(), hit("Mountain Echo", arrangers=["Ben Sample"]), None),
    "different number": (
        work(title="Suite Nr. 1", arrangers=("Ben Sample",)),
        hit("Suite Nr. 2", arrangers=["Ben Sample"]),
        None,
    ),
    "same number": (
        work(title="Suite Nr. 1", arrangers=("Ben Sample",)),
        hit("Suite Nr 1", arrangers=["Ben Sample"]),
        HIGH,
    ),
    "no title": (arrangement(), Hit(order_number="FP-1"), None),
    # 5 Confidence
    "neither names an arranger, composers agree": (
        work(composers=("Ada Example",)),
        hit(composers=["Example, Ada"]),
        HIGH,
    ),
    "work without arranger, product with one": (
        work(composers=("Ada Example",)),
        hit(composers=["Ada Example"], arrangers=["Ben Sample"]),
        MEDIUM,
    ),
    "only the title": (work(WorkType.MEDLEY), hit(), MEDIUM),
    "product names no persons": (arrangement(), hit(), MEDIUM),
}


@pytest.mark.parametrize(("facts", "found", "expected"), CASES.values(), ids=CASES.keys())
def test_rules(facts: WorkFacts, found: Hit, expected: Confidence | None) -> None:
    assert confidence(facts, found) == expected


@pytest.mark.scenario("publishers > Matching products > Same title and arranger")
def test_same_title_and_arranger() -> None:
    assert confidence(arrangement(), hit(arrangers=["Ben Sample"])) == HIGH


@pytest.mark.scenario("publishers > Matching products > Another arranger")
def test_another_arranger() -> None:
    assert match(arrangement(), hit(arrangers=["Cleo Other"])) is None


@pytest.mark.scenario("publishers > Matching products > Arrangement of the searched original")
def test_arrangement_of_the_searched_original() -> None:
    original = work(WorkType.ORIGINAL, composers=("Ada Example",))
    assert match(original, hit(composers=["Ada Example"], arrangers=["Ben Sample"])) is None


@pytest.mark.scenario("publishers > Matching products > Title only")
def test_title_only() -> None:
    assert confidence(work(WorkType.MEDLEY), hit()) == MEDIUM


@pytest.mark.scenario("publishers > Matching products > Unknown arranger")
def test_unknown_arranger() -> None:
    facts = work(composers=("Ada Example",))
    found = hit(composers=["Ada Example"], arrangers=["Ben Sample"])
    assert confidence(facts, found) == MEDIUM


@pytest.mark.scenario("publishers > Matching products > Different number in the title")
def test_different_number_in_the_title() -> None:
    assert match(work(title="Suite Nr. 1"), hit("Suite Nr. 2")) is None


@pytest.mark.parametrize(
    ("first", "second", "similar"),
    [
        ("Вечерний свет 2", "Утренний мост 2", False),
        ("Вечерний свет 2", "ВЕЧЕРНИЙ СВЕТ 2", True),  # noqa: RUF001
        ("Вечерний свет (Band)", "Вечерний свет", True),
        ("Suite Вечер", "Suite Утро", False),
        ("朝の歌 No. 1", "夜の橋 No. 1", False),
        ("朝の歌 No. 1", "朝の歌 no 1", True),
        ("Вечерний свет", "Утренний мост", False),
        ("Müller's Marsch", "Mueller's Marsch", True),
        ("Dvořák-Suite", "Dvorak Suite", True),
        ("...", "???", False),
    ],
)
def test_titles_keep_the_words_of_every_script(first: str, second: str, similar: bool) -> None:
    assert similar_titles(first, second) is similar


def test_persons_in_mixed_scripts() -> None:
    assert not same_person("Anna Светлова", "Anna Мостова")
    assert same_person("А. Светлова", "Анна Светлова")  # noqa: RUF001


@pytest.mark.parametrize(
    ("facts", "found", "confirmed"),
    [
        (arrangement(iswc="T-000.000.001-0"), hit("Another Name", iswc="t0000000010"), True),
        (work(ismns=frozenset({"M-000-00001-1"})), hit("Another", ismn="9790000000011"), False),
        (arrangement(iswc="T-000.000.001-0"), hit("Another Name", iswc="T-000.000.002-0"), False),
        (arrangement(), hit("Another Name"), False),
    ],
)
def test_identifiers(facts: WorkFacts, found: Hit, confirmed: bool) -> None:
    result = match(facts, found)
    assert (result is not None and result.confirmed) == confirmed


def test_ismn_of_a_linked_edition_confirms_in_either_form() -> None:
    from anthology.publishers.adapters import normalize

    number = "979-0-2345-6789-"
    code = next(c for d in range(10) if (c := normalize.ismn(f"{number}{d}")))
    old = "M-" + code[4:]
    assert match(work(ismns=frozenset({code})), hit("Another", ismn=old)).confirmed
    assert match(work(ismns=frozenset({old})), hit("Another", ismn=code)).confirmed


def test_identifiers_do_not_overrule_persons_or_kind() -> None:
    facts = arrangement(iswc="T-1")
    assert match(facts, hit(iswc="T-1", arrangers=["Cleo Other"])) is None
    original = work(WorkType.ORIGINAL, iswc="T-1")
    assert match(original, hit(iswc="T-1", arrangers=["Ben Sample"])) is None


@pytest.mark.parametrize(
    ("first", "second", "same"),
    [
        ("J. de Haan", "Jacob de Haan", True),
        ("Haan, Jacob de", "Jacob de Haan", True),
        ("de Haan", "Jacob de Haan", True),
        ("Jan de Haan", "Jacob de Haan", False),
        ("J. S. Example", "Johann Sebastian Example", True),
        ("Jacob de Hahn", "Jacob de Haan", False),
    ],
)
def test_persons(first: str, second: str, same: bool) -> None:
    assert same_person(first, second) == same


def test_incomplete_hits_are_never_matched() -> None:
    incomplete = hit(complete=False)
    assert match(arrangement(), incomplete) is None
    assert unreadable(arrangement(), incomplete)
    assert not unreadable(arrangement(), hit("Mountain Echo", complete=False))
    assert not unreadable(arrangement(), hit())


@pytest.mark.parametrize(
    ("facts", "expected"),
    [
        (arrangement(), [Query("Harbor Lights", "Sample"), Query("Harbor Lights")]),
        (
            work(title="Harbor Lights (arr.)", composers=("Haan, Jacob de",)),
            [Query("Harbor Lights", "Haan"), Query("Harbor Lights")],
        ),
        (work(arrangers=("Traditional",)), [Query("Harbor Lights")]),
        (work(), [Query("Harbor Lights")]),
    ],
)
def test_queries(facts: WorkFacts, expected: list[Query]) -> None:
    assert queries(facts) == expected
