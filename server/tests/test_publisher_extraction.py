"""What a language model gets of a page and what of its answer is taken over
(``publishers/extraction.py``; change publisher-adapters-core-split 3.1, 3.2)."""

import json

import pytest
from bs4 import BeautifulSoup

from anthology.core import language_model
from anthology.publishers import extraction
from anthology.publishers.adapters import normalize
from anthology.publishers.extraction import PageText, check_product, check_results, page_text

EMPTY = {"value": "", "evidence": ""}


def read(html: str, limit: int = 10_000) -> PageText:
    soup = BeautifulSoup(html, "html.parser")
    return page_text(
        soup, lambda href: f"https://shop.test{href}" if href.startswith("/") else None, limit
    )


def answer(**values) -> dict:
    """An answer with the given fields, each as (value, evidence); the others empty."""
    built = {name: EMPTY for name in extraction.SINGLE_FIELDS}
    built |= {name: [] for name in extraction.PERSON_FIELDS}
    for name, value in values.items():
        if name in extraction.PERSON_FIELDS:
            built[name] = [{"value": v, "evidence": e} for v, e in value]
        else:
            built[name] = {"value": value[0], "evidence": value[1]}
    return built


def taken(page: str, name: str, value: str, evidence: str):
    """The value of ``name`` that is taken over from a page of these lines, or None."""
    text = PageText("Harbor Lights\n" + page, {})
    given = [(value, evidence)] if name in extraction.PERSON_FIELDS else (value, evidence)
    title = ("Harbor Lights", "Harbor Lights")
    found = check_product(answer(**{"title": title, name: given}), text)
    return found.get("duration_sec" if name == "duration" else name)


# --- the text ---------------------------------------------------------------------------------


def test_the_frame_of_a_page_is_left_out_unless_it_holds_the_heading() -> None:
    text = read(
        "<body><header>Shop header</header><nav>Menu</nav>"
        "<article><header><h2>Harbor Lights</h2></header><p>Grade: 3</p>"
        "<aside>Inside the article</aside></article>"
        "<div><aside>Advert</aside></div><footer>Imprint</footer></body>"
    )

    assert text.marked == "Harbor Lights\nGrade: 3\nInside the article"
    heading = read("<header><h1>Harbor Lights</h1><p>Ada Example</p></header><p>Text</p>")
    assert heading.marked == "Harbor Lights\nAda Example\nText"


def test_a_page_wrapped_in_a_form_is_read_without_its_controls() -> None:
    text = read(
        "<form><h1>Harbor Lights</h1><input type='hidden' value='token'>"
        "<select><option>Currency</option></select><button>Buy</button>"
        "<textarea>Note</textarea><p>Grade: 3</p></form>"
    )

    assert text.marked == "Harbor Lights\nGrade: 3"


def test_scripts_hidden_elements_and_comments_are_left_out() -> None:
    text = read(
        "<script>var a</script><style>p{}</style><template>Later</template><!-- note -->"
        "<p hidden>One</p><p style='display: none'>Two</p><div style='visibility:hidden'>3</div>"
        "<p>Seen <b>in</b> one<br>line</p><table><tr><td>Grade</td><td>3</td></tr></table>"
    )

    assert text.marked == "Seen in one\nline\nGrade 3"


def test_links_to_the_website_are_numbered() -> None:
    text = read(
        "<a href='/a'>First</a> <a href='https://evil.test/x'>Elsewhere</a> "
        "<a href='/b'>Second</a> <a href='/a'>First again</a> <a href='/c'><img src='x'></a>"
    )

    assert text.marked == "[1] First Elsewhere [2] Second [1] First again"
    assert text.links == {1: "https://shop.test/a", 2: "https://shop.test/b"}


def test_the_text_is_cut_at_a_line_and_keeps_only_its_links() -> None:
    html = "<p><a href='/a'>First</a></p><p>Second line</p><p><a href='/b'>Third</a></p>"

    text = read(html, limit=25)

    assert text.marked == "[1] First\nSecond line"
    assert text.links == {1: "https://shop.test/a"}


# --- the check --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("page", "name", "value", "evidence"),
    [
        ("Highland Cathedral", "title", "Highland Cathedral", "Highland Cathedral"),
        ("Original: Lanterns at Sea", "original_title", "Lanterns at Sea",
         "Original: Lanterns at Sea"),
        ("For Concert Band", "instrumentation", "Concert Band", "For Concert Band"),
        ("Art. FP-001", "order_number", "FP-001", "Art. FP-001"),
        ("Arr. Jacob de Haan", "arrangers", "Jacob de Haan", "Arr. Jacob de Haan"),
        ("Composer: J. S. Bach", "composers", "J.S. Bach", "Composer: J. S. Bach"),
        ("ISMN 979-0-001-14080-5", "ismn", "9790001140805", "ISMN 979-0-001-14080-5"),
        ("ISMN M-001-14080-5", "ismn", "M-001-14080-5", "ISMN M-001-14080-5"),
        ("ISWC T-034.524.680-1", "iswc", "T0345246801", "ISWC T-034.524.680-1"),
        ("Grade: 3", "grade", "3", "Grade: 3"),
        ("Grade: 3-4", "grade", "3-4", "Grade: 3-4"),
        ("Grade: 3.", "grade", "3", "Grade: 3."),
        ("Grade: 3\u00bd", "grade", "3\u00bd", "Grade: 3\u00bd"),
        ("Grade: 3\u00bd", "grade", "3 1/2", "Grade: 3\u00bd"),
        ("Duration: 5:03", "duration", "5:03", "Duration: 5:03"),
        ("Dauer: 5 Min. 30 Sek.", "duration", "5 Min. 30 Sek.", "Dauer: 5 Min. 30 Sek."),
        ("Duration 5'30\"", "duration", "5'30\"", "Duration 5'30\""),
        # quotes and dashes of the page in another form
        ("\u201eDie Fahrt\u201c \u2013 Suite", "title", '"Die Fahrt" - Suite',
         "\u201eDie Fahrt\u201c \u2013 Suite"),
        ("Ha\u00adrbor\u200b Song", "title", "Harbor Song", "Harbor Song"),
        ("\u0412\u0435\u0447\u0435\u0440 \u043d\u0430 \u0440\u0435\u043a\u0435", "title",
         "\u0412\u0435\u0447\u0435\u0440 \u043d\u0430 \u0440\u0435\u043a\u0435",
         "\u0412\u0435\u0447\u0435\u0440 \u043d\u0430 \u0440\u0435\u043a\u0435"),
    ],
)  # fmt: skip
def test_a_value_its_passage_supports_is_taken_over(
    page: str, name: str, value: str, evidence: str
) -> None:
    assert taken(page, name, value, evidence) is not None


@pytest.mark.parametrize(
    ("page", "name", "value", "evidence"),
    [
        ("Highland Cathedral", "title", "Highland Cathe", "Highland Cathedral"),
        ("Original: Lanterns at Sea", "original_title", "Lanterns of Sea",
         "Original: Lanterns at Sea"),
        ("For Concert Bands", "instrumentation", "Concert Band", "For Concert Bands"),
        ("Art. FP-0012", "order_number", "FP-001", "Art. FP-0012"),
        ("Arr. Jacob de Haan", "arrangers", "Haan Jacob", "Arr. Jacob de Haan"),
        ("ISMN 979-0-001-14080-5", "ismn", "9790001140812", "ISMN 979-0-001-14080-5"),
        ("ISWC T-034.524.680-1", "iswc", "T0345246802", "ISWC T-034.524.680-1"),
        ("Grade: 3-4", "grade", "3", "Grade: 3-4"),
        ("Grade: 3-4", "grade", "4", "Grade: 3-4"),
        ("Grade: 3 - 4", "grade", "3", "Grade: 3"),
        ("Grade: 2,3", "grade", "3", "Grade: 2,3"),
        ("Grade: 3 to 4", "grade", "3", "Grade: 3"),
        ("Grade: 3+", "grade", "3", "Grade: 3+"),
        ("Grade: 3\u00bd", "grade", "3", "Grade: 3\u00bd"),
        ("Duration: 5:03", "duration", "3:05", "Duration: 5:03"),
        ("Duration: 15:03", "duration", "5:03", "Duration: 15:03"),
        ("Dauer: 5 Min. 30 Sek.", "duration", "5 Min.", "Dauer: 5 Min. 30 Sek."),
        ("Duration 5'30\"", "duration", "5'", "Duration 5'30\""),
        # the passage itself
        ("Grade: 3", "grade", "3", "Level: 3"),
        ("Grade: 3", "grade", "4", "Grade: 3"),
        ("Grade: 3", "grade", "3", ""),
        ("Grade: 3", "grade", "", "Grade: 3"),
        ("x " * 200 + "Grade: 3", "grade", "3", "x " * 200 + "Grade: 3"),
    ],
)  # fmt: skip
def test_a_value_its_passage_does_not_support_is_discarded(
    page: str, name: str, value: str, evidence: str
) -> None:
    assert taken(page, name, value, evidence) is None


@pytest.mark.scenario("publishers > LLM adapter safeguards > Evidence not on page")
def test_an_arranger_whose_evidence_is_not_on_the_page_is_discarded() -> None:
    assert taken("Grade: 3", "arrangers", "Ben Sample", "Arranger: Ben Sample") is None


@pytest.mark.scenario("publishers > LLM adapter safeguards > Value not in its evidence")
def test_an_arranger_outside_its_passage_is_discarded() -> None:
    page = "Arranger: Ben Sample\nGrade: 3"

    assert taken(page, "arrangers", "Ben Sample", "Grade: 3") is None


@pytest.mark.scenario("publishers > LLM adapter safeguards > Name in another order")
def test_a_name_written_the_other_way_round() -> None:
    assert taken("de Haan, Jacob", "arrangers", "Jacob de Haan", "de Haan, Jacob") == [
        "Jacob de Haan"
    ]
    assert taken("de Haan, Jacob", "arrangers", "de Haan, Jacob", "de Haan, Jacob")


@pytest.mark.scenario("publishers > LLM adapter safeguards > Two names mixed")
def test_two_names_are_not_mixed() -> None:
    page = "arr. Jacob de Haan, Jan Van der Roost"

    assert taken(page, "arrangers", "Jan de Haan", page) is None
    assert taken(page, "arrangers", "Jan Jacob de Haan", page) is None
    assert taken(page, "arrangers", "Jacob de Haan", page) == ["Jacob de Haan"]
    assert taken(page, "arrangers", "Jan Van der Roost", page) == ["Jan Van der Roost"]


@pytest.mark.scenario("publishers > LLM adapter safeguards > Part of a range")
def test_a_part_of_a_range_is_discarded() -> None:
    assert taken("Grade: 3-4", "grade", "3", "Grade: 3-4") is None


def test_without_a_title_there_is_no_product() -> None:
    text = PageText("Grade: 3", {})

    assert check_product(answer(grade=("3", "Grade: 3")), text) == {}


def test_values_are_converted_and_keep_their_passages() -> None:
    text = PageText("Harbor Lights\nDauer: 5 Min. 30 Sek.\n[1] Arr. Ben Sample", {1: "u"})

    found = check_product(
        answer(
            title=("Harbor Lights", "Harbor Lights"),
            duration=("5 Min. 30 Sek.", "Dauer: 5 Min. 30 Sek."),
            arrangers=[("Ben Sample", "[1] Arr. Ben Sample"), ("Ben Sample", "Arr. Ben Sample")],
        ),
        text,
    )

    assert found["duration_sec"] == 330 and found["arrangers"] == ["Ben Sample"]
    assert found["excerpts"] == {
        "title": "Harbor Lights",
        "duration_sec": "Dauer: 5 Min. 30 Sek.",
        "arrangers": "Arr. Ben Sample",
    }


@pytest.mark.parametrize(
    ("written", "seconds"),
    [("5 Min. 30 Sek.", 330), ("5 min", 300), ("4 minutes and 5 seconds", 245),
     ("ca. 3 Minuten", 180), ("5 minor", None)],
)  # fmt: skip
def test_durations_in_words(written: str, seconds: int | None) -> None:
    assert normalize.duration(written) == seconds


def test_results_with_unknown_link_numbers_are_discarded() -> None:
    text = PageText("[1] Harbor Lights\n[2] Harbor Songs", {1: "a", 2: "b"})
    found = check_results(
        {
            "results": [
                {"title": "Harbor Lights", "evidence": "Harbor Lights", "link": 1},
                {"title": "Harbor Songs", "evidence": "Harbor Songs", "link": 9},
                {"title": "Invented", "evidence": "Invented", "link": 2},
                {"title": "Harbor Lights", "evidence": "[1] Harbor Lights", "link": 1},
            ]
        },
        text,
    )

    assert found == [("Harbor Lights", 1)]


@pytest.mark.parametrize("bad", [{}, {"results": [{"title": 1}]}, {"results": "none"}])
def test_an_answer_of_another_form(bad: dict) -> None:
    with pytest.raises(extraction.BadAnswer):
        check_results(bad, PageText("x", {}))
    with pytest.raises(extraction.BadAnswer):
        check_product(bad, PageText("x", {}))


def test_instructions_and_schemas_hold_no_code_word() -> None:
    sent = language_model.CODE_WORD_INSTRUCTIONS + "".join(extraction.INSTRUCTIONS.values())
    sent += json.dumps(list(extraction.SCHEMAS.values()))
    words = {word.strip(".,:()\"'").casefold() for word in sent.split()}

    assert not words & set(language_model.CODE_WORDS)


def test_the_key_of_a_stored_answer() -> None:
    key = extraction.answer_key("openai", "model.test", "m", extraction.PRODUCT, "text")

    assert key == extraction.answer_key("openai", "model.test", "m", extraction.PRODUCT, "text")
    others = [
        ("anthropic", "model.test", "m", extraction.PRODUCT, "text"),
        ("openai", "other.test", "m", extraction.PRODUCT, "text"),
        ("openai", "model.test", "n", extraction.PRODUCT, "text"),
        ("openai", "model.test", "m", extraction.RESULTS, "text"),
        ("openai", "model.test", "m", extraction.PRODUCT, "other"),
    ]
    assert key not in {extraction.answer_key(*values) for values in others}


# --- reservations -----------------------------------------------------------------------------


def test_the_meta_element() -> None:
    def reserved(html: str) -> bool:
        return extraction.meta_reserved(BeautifulSoup(html, "html.parser"))

    assert reserved('<meta name="tdm-reservation" content="1">')
    assert not reserved('<meta name="tdm-reservation" content="0"><meta name="x" content="1">')


@pytest.mark.parametrize(
    ("location", "path", "matches"),
    [
        ("/", "/shop/1", True),
        ("/shop", "/shop/1", True),
        ("/shop$", "/shop/1", False),
        ("/shop/*", "/shop/1", True),
        ("/*/1$", "/shop/1", True),
        ("/*/1$", "/shop/11", False),
        ("*.html$", "/a/b.html", True),
        ("/a*b*c", "/a-x-b-y-c", True),
        ("/a*c*b", "/a-b-c", False),
        ("/sh%20op", "/sh op/1", True),
        ("/other", "/shop/1", False),
    ],
)
def test_locations_of_the_reservation_file(location: str, path: str, matches: bool) -> None:
    assert extraction.path_reserved([(location, True)], path) is matches


def test_the_first_matching_rule_decides() -> None:
    rules = extraction.tdm_rules(
        json.dumps(
            [
                {"location": "/free/", "tdm-reservation": 0},
                {"location": "/", "tdm-reservation": 1, "tdm-policy": "https://x"},
            ]
        ).encode()
    )

    assert not extraction.path_reserved(rules, "/free/1")
    assert extraction.path_reserved(rules, "/shop/1")


@pytest.mark.parametrize("body", [b"<html>", b"{}", b'[{"tdm-reservation": 1}]', b"[1]"])
def test_a_file_that_is_no_reservation_file(body: bytes) -> None:
    assert extraction.tdm_rules(body) is None
