"""The generic publisher adapters (spec: publishers, Generic adapters without code; change
publisher-registry 3.1)."""

import json
from dataclasses import asdict
from pathlib import Path

import pytest
from anthology_fake_publisher.app import Answer
from anthology_fake_publisher.catalogue import PIECES, ismn
from sqlalchemy.ext.asyncio import AsyncEngine

from anthology.db import create_sessionmaker
from anthology.publishers.adapters import loading, normalize
from anthology.publishers.adapters.base import ConfigError, Hit, Query
from anthology.publishers.adapters.html_selectors import HtmlSelectorsAdapter
from anthology.publishers.adapters.loading import load_adapters
from anthology.publishers.adapters.structured_data import StructuredDataAdapter
from anthology.publishers.errors import Wait
from anthology.publishers.network import Origin, parse_url
from tests.publisher_helpers import Clock, Rig, add_publisher, fake_publisher

pytestmark = pytest.mark.usefixtures("clean_db")

FIRST = PIECES[0]
QUERY = Query("Harbor Lights")
WEBSITE = Origin.of(parse_url("http://fake.test"))


async def search(engine: AsyncEngine, adapter, config: dict, *, limit: int = 3, **answers):
    """The hits of ``adapter`` at the fake site with ``answers`` set; ``{site}`` in the
    configuration is the website."""
    async with fake_publisher() as (website, site):
        for path, answer in answers.items():
            site.answers["/" + path.replace("__", "/")] = answer
        sessionmaker = create_sessionmaker(engine)
        rig = Rig(sessionmaker, Clock())
        client = rig.client(await add_publisher(sessionmaker, website), website)
        config = adapter.validate(
            {name: value.replace("{site}", website) for name, value in config.items()},
            Origin.of(parse_url(website)),
        )
        while True:
            try:
                hits = await adapter.search(client, config, QUERY, limit)
                break
            except Wait as wait:
                rig.clock.advance(wait.seconds)
        await rig.network.aclose()
        return hits, website, site


def structured(kind: str = "products") -> dict:
    return {"search_url": "{site}/search?q={query}&kind=" + kind}


SELECTORS = {
    "search_url": "{site}/search?q={query}&kind=plain",
    "item": "li.result",
    "title": "a.title",
    "link": "a.title@href",
    "detail_composer": ".composer",
    "detail_arranger": ".arranger",
    "detail_original": ".original",
    "detail_instrumentation": ".instrumentation",
    "detail_grade": ".grade",
    "detail_duration": ".duration",
    "detail_order_number": ".order-number",
    "detail_ismn": ".ismn",
    "detail_iswc": ".iswc",
}


def facts(piece, link: str) -> dict:
    return {
        "title": piece.title,
        "composers": [piece.composer],
        "arrangers": [piece.arranger],
        "original_title": piece.original,
        "instrumentation": piece.instrumentation,
        "grade": piece.grade,
        "duration_sec": piece.seconds,
        "order_number": piece.order_number,
        "ismn": piece.ismn,
        "iswc": piece.iswc,
        "link": link,
    }


def fields(hit: Hit) -> dict:
    return {
        name: value
        for name, value in asdict(hit).items()
        if name not in ("excerpts", "complete", "key", "from_model")
    }


@pytest.mark.scenario(
    "publishers > Generic adapters without code > Structured data on product pages"
)
async def test_json_ld_of_product_pages(engine: AsyncEngine) -> None:
    hits, website, site = await search(engine, StructuredDataAdapter(), structured())

    assert [fields(hit) for hit in hits] == [
        facts(piece, f"{website}/products/{piece.id}") for piece in PIECES[:3]
    ]
    assert set(hits[0].excerpts) == set(facts(FIRST, "")) - {"link"}
    # At most ``limit`` product pages.
    assert [p for p in site.paths if p.startswith("/products/")] == [
        "/products/1",
        "/products/2",
        "/products/3",
    ]


@pytest.mark.scenario("publishers > Generic adapters without code > Microdata")
async def test_microdata_only(engine: AsyncEngine) -> None:
    hits, website, _site = await search(engine, StructuredDataAdapter(), structured("microdata"))

    assert [fields(hit) for hit in hits] == [
        facts(piece, f"{website}/microdata/{piece.id}") for piece in PIECES[:3]
    ]


async def test_result_links_by_a_selector(engine: AsyncEngine) -> None:
    config = structured() | {"result_link": "li.result a"}

    hits, website, _site = await search(engine, StructuredDataAdapter(), config, limit=2)

    assert [hit.link for hit in hits] == [f"{website}/products/1", f"{website}/products/2"]


@pytest.mark.scenario("publishers > Adapter types > Configurable adapter without code")
@pytest.mark.scenario("publishers > Generic adapters without code > Selectors with a product page")
async def test_selectors_for_the_list_and_the_product_page(engine: AsyncEngine) -> None:
    hits, website, _site = await search(engine, HtmlSelectorsAdapter(), SELECTORS)

    assert [fields(hit) for hit in hits] == [
        facts(piece, f"{website}/plain/{piece.id}") for piece in PIECES[:3]
    ]
    assert hits[0].excerpts["title"] == FIRST.title
    assert hits[0].excerpts["composers"] == FIRST.composer


async def test_the_list_wins_over_the_product_page_and_every_person_counts(
    engine: AsyncEngine,
) -> None:
    listing = (
        '<ul><li class="r"><a href="/p">From the list</a><i>A One</i><i>B Two</i></li>'
        '<li class="r"></li></ul>'
    )
    detail = '<h1>From the page</h1><i class="c">C Three</i><b>5\'30"</b><b>9:99</b>'
    config = {
        "search_url": "{site}/list?q={query}",
        "item": "li.r",
        "title": "a",
        "composer": "i",
        "link": "a@href",
        "detail_title": "h1",
        "detail_composer": ".c",
        "detail_duration": "b",
    }

    hits, _website, _site = await search(
        engine, HtmlSelectorsAdapter(), config, list=Answer(body=listing), p=Answer(body=detail)
    )

    [hit] = hits  # the empty result is left out
    assert (hit.title, hit.composers, hit.duration_sec) == (
        "From the list",
        ["A One", "B Two"],
        330,
    )


@pytest.mark.scenario("publishers > Generic adapters without code > Script link on a page")
@pytest.mark.parametrize("kind", ["selectors", "structured"])
async def test_a_script_link_is_dropped(engine: AsyncEngine, kind: str) -> None:
    listing = (
        '<ul><li class="r"><a href="javascript:alert(1)">Evil</a></li></ul>'
        '<script type="application/ld+json">{"@type": "ItemList", "itemListElement": '
        '[{"url": "javascript:alert(1)", "name": "Evil"}]}</script>'
    )
    if kind == "selectors":
        adapter = HtmlSelectorsAdapter()
        config = {"item": "li.r", "title": "a", "link": "a@href", "detail_composer": "p"}
    else:
        adapter, config = StructuredDataAdapter(), {}
    config["search_url"] = "{site}/list?q={query}"

    hits, _website, site = await search(engine, adapter, config, list=Answer(body=listing))

    assert [(hit.title, hit.link) for hit in hits] == [("Evil", None)]
    assert site.paths == ["/robots.txt", "/list"]


@pytest.mark.parametrize("selector", ["a", "a@href"])
async def test_a_link_selector_reads_the_address(engine: AsyncEngine, selector: str) -> None:
    listing = '<ul><li class="r"><a href="/p">Here</a></li></ul>'
    config = {"search_url": "{site}/list?q={query}", "item": "li.r", "title": "a"}

    hits, website, _site = await search(
        engine, HtmlSelectorsAdapter(), config | {"link": selector}, list=Answer(body=listing)
    )

    assert [hit.link for hit in hits] == [f"{website}/p"]


async def test_links_to_other_sites_are_dropped(engine: AsyncEngine) -> None:
    listing = '<ul><li class="r"><a href="http://elsewhere.test/p">Away</a></li></ul>'
    config = {"search_url": "{site}/list?q={query}", "item": "li.r", "title": "a"}

    hits, _website, _site = await search(
        engine, HtmlSelectorsAdapter(), config | {"link": "a@href"}, list=Answer(body=listing)
    )

    assert [(hit.title, hit.link) for hit in hits] == [("Away", None)]


def product(body: str) -> Answer:
    return Answer(body=body)


def ld(data: str) -> str:
    return f'<script type="application/ld+json">{data}</script>'


@pytest.mark.parametrize(
    "data",
    ["{not json", "[" * 100_000 + "]" * 100_000, '"text"', "null"],
    ids=["broken", "deeply nested", "a string", "null"],
)
async def test_unusable_json_ld_is_no_data(engine: AsyncEngine, data: str) -> None:
    page = product(ld(data) + ld('{"@type": "Product", "name": "Good"}'))

    hits, _website, _site = await search(
        engine, StructuredDataAdapter(), structured(), limit=1, products__1=page
    )

    assert [hit.title for hit in hits] == ["Good"]


async def test_a_deeply_nested_page_is_no_data(engine: AsyncEngine) -> None:
    page = product("<div itemscope>" + "<div>" * 50_000 + "x")

    hits, website, _site = await search(
        engine, StructuredDataAdapter(), structured(), limit=1, products__1=page
    )

    assert [(hit.title, hit.link) for hit in hits] == [(None, f"{website}/products/1")]


async def test_other_shapes_of_structured_data(engine: AsyncEngine) -> None:
    data = {
        "@graph": [
            {"@type": "WebPage", "mainEntity": {"@type": ["schema:CreativeWork"], "name": "Graph"}},
            {
                "@type": "https://schema.org/Product",
                "author": "Ada Example",
                "contributor": [
                    {"@type": "Person", "name": "Ben Sample", "jobTitle": "Bearbeiter"},
                    {
                        "@type": "Role",
                        "roleName": "Arranger",
                        "contributor": {"name": "Cleo Testcase"},
                    },
                    {"@type": "Person", "name": "Not Me", "jobTitle": "Lyricist"},
                ],
                "exampleOfWork": {"name": "The Original"},
                "additionalProperty": [
                    {"name": "Besetzung", "value": "Brass Band"},
                    {"name": "Schwierigkeitsgrad", "value": 3},
                ],
                "timeRequired": "PT2M",
                "mpn": 4711,
                "identifier": [{"propertyID": "ISMN", "value": "M-9000-0001-5"}],
                "isbn": "978-3-16-148410-0",
                "url": "/canonical",
            },
            {"@type": "Organization", "name": "Not a product", "sku": "X"},
        ]
    }

    hits, website, _site = await search(
        engine,
        StructuredDataAdapter(),
        structured(),
        limit=1,
        products__1=product(ld(json.dumps(data))),
    )

    [hit] = hits
    assert (hit.title, hit.composers, hit.original_title) == (
        "Graph",
        ["Ada Example"],
        "The Original",
    )
    assert hit.arrangers == ["Ben Sample", "Cleo Testcase"]
    assert (hit.instrumentation, hit.grade, hit.duration_sec) == ("Brass Band", "3", 120)
    assert hit.order_number == "4711"
    assert hit.link == f"{website}/canonical"


async def test_the_charset_of_the_header_counts(engine: AsyncEngine) -> None:
    body = ld('{"@type": "Product", "name": "Übung"}').encode("iso-8859-1")
    page = Answer(body=body, content_type="text/html; charset=ISO-8859-1")

    hits, _website, _site = await search(
        engine, StructuredDataAdapter(), structured(), limit=1, products__1=page
    )

    assert hits[0].title == "Übung"


async def test_long_texts_are_cut(engine: AsyncEngine) -> None:
    page = product(ld(json.dumps({"@type": "Product", "name": "x" * 900})))

    hits, _website, _site = await search(
        engine, StructuredDataAdapter(), structured(), limit=1, products__1=page
    )

    assert len(hits[0].title) == 500


# --- normalisation ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "seconds"),
    [
        ("PT4M30S", 270),
        ("PT1H2M3S", 3723),
        ("P0DT7M", 420),
        ("5:30", 330),
        ("Duration: 1:02:03", 3723),
        ("5'30\"", 330),
        ("5\u201930\u201d", 330),
        ("5'30''", 330),
        ("5\u203230\u2033", 330),
        ("7'", 420),
        ("ca. 3:05 min", 185),
        ("P", None),
        ("PT", None),
        ("soon", None),
        ("5:99", None),
        ("0:00", None),
        (None, None),
    ],
)
def test_durations(value: str | None, seconds: int | None) -> None:
    assert normalize.duration(value) == seconds


def test_ismn() -> None:
    code = ismn(1234567)
    assert len(code) == 13
    dashed = f"979-0-{code[4:8]}-{code[8:12]}-{code[12]}"
    assert normalize.ismn(code) == code
    assert normalize.ismn(int(code)) == code
    assert normalize.ismn(f"ISMN {dashed}") == code
    assert normalize.ismn(f"M-{code[4:8]}-{code[8:12]}-{code[12]}") == code
    wrong = code[:-1] + str((int(code[-1]) + 1) % 10)
    assert normalize.ismn(wrong) is None
    assert normalize.ismn(f"{wrong}, {code}") == code  # the first valid one
    for value in ("9783161484100", code + "7", "", None, "M-12"):
        assert normalize.ismn(value) is None, value


# --- configuration ----------------------------------------------------------------------------


def refused(adapter, config: dict) -> tuple[str, str]:
    with pytest.raises(ConfigError) as error:
        adapter.validate(config, WEBSITE)
    return error.value.field, error.value.reason


@pytest.mark.parametrize(
    ("config", "expected"),
    [
        ({}, ("search_url", "required")),
        ({"search_url": "http://fake.test/s"}, ("search_url", "missing_placeholder")),
        ({"search_url": "http://other.test/s?q={query}"}, ("search_url", "other_origin")),
        ({"search_url": "http://fake.test:81/s?q={query}"}, ("search_url", "other_origin")),
        ({"search_url": "http://{query}.fake.test/s"}, ("search_url", "other_origin")),
        ({"search_url": "/search?q={query}"}, ("search_url", "invalid_url")),
        ({"search_url": 7}, ("search_url", "not_text")),
        ({"colour": "red"}, ("colour", "unknown_field")),
        (
            {"search_url": "http://fake.test/s?q={query}", "result_link": "a["},
            ("result_link", "invalid_selector"),
        ),
        (
            {"search_url": "http://fake.test/s?q={query}", "result_link": "a" * 301},
            ("result_link", "too_long"),
        ),
    ],
)
def test_invalid_configurations(config: dict, expected: tuple[str, str]) -> None:
    assert refused(StructuredDataAdapter(), config) == expected


def test_selectors_need_an_item_and_a_title() -> None:
    adapter = HtmlSelectorsAdapter()
    url = {"search_url": "https://www.fake.test/s?q={query}"}

    assert refused(adapter, url) == ("item", "required")
    assert refused(adapter, url | {"item": "li"}) == ("title", "required")
    assert refused(adapter, url | {"item": "li@id", "title": "a"}) == ("item", "invalid_selector")
    assert refused(adapter, url | {"item": "li", "title": "@href"}) == ("title", "invalid_selector")
    stored = adapter.validate(
        url | {"item": " li ", "title": 'a[href*="x@y"]', "grade": ""}, WEBSITE
    )
    assert stored == url | {"item": "li", "title": 'a[href*="x@y"]'}


def test_the_installed_adapters(tmp_path: Path) -> None:
    adapters, plugins = load_adapters(tmp_path / "plugins")

    assert plugins == []
    assert set(adapters) >= {"structured_data", "html_selectors"}
    names = [field.name for field in adapters["html_selectors"].fields]
    assert names[:4] == ["search_url", "item", "title", "composer"]
    assert "detail_title" in names and "detail_link" not in names


def test_a_broken_adapter_is_left_out(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    class Entry:
        def __init__(self, name: str, result) -> None:
            self.name, self.result = name, result

        def load(self):
            if isinstance(self.result, Exception):
                raise self.result
            return self.result

    class Newer(StructuredDataAdapter):
        interface_version = 2

    entries = [
        Entry("broken", ImportError("gone")),
        Entry("newer", Newer),
        Entry("good", StructuredDataAdapter),
    ]
    monkeypatch.setattr(loading, "installed_entry_points", lambda group, folder: entries)

    adapters, _plugins = load_adapters(tmp_path / "plugins")

    assert list(adapters) == ["good"]


NOTHING = Answer(body="<h1>Not the product</h1>")


@pytest.mark.parametrize(
    "product",
    [Answer(status=500), Answer(body="%PDF", content_type="application/pdf"), NOTHING],
    ids=["failed", "not metadata", "no product"],
)
@pytest.mark.parametrize("kind", ["selectors", "structured"])
async def test_a_hit_without_product_data_is_incomplete(
    engine: AsyncEngine, kind: str, product: Answer
) -> None:
    if kind == "selectors":
        adapter, config, path = HtmlSelectorsAdapter(), SELECTORS, "plain__1"
    else:
        adapter, config, path = StructuredDataAdapter(), structured(), "products__1"

    hits, _website, _site = await search(engine, adapter, config, limit=2, **{path: product})

    assert [hit.complete for hit in hits] == [False, True]
    # A title from the result list stays; the fake's ItemList names none.
    assert hits[0].title == (FIRST.title if kind == "selectors" else None)


@pytest.mark.parametrize("kind", ["selectors", "structured"])
async def test_a_hit_without_a_usable_link_is_incomplete(engine: AsyncEngine, kind: str) -> None:
    listing = (
        '<ul><li class="r"><a href="javascript:void(0)">Evil</a></li></ul>'
        '<script type="application/ld+json">{"@type": "ItemList", "itemListElement": '
        '[{"url": "javascript:void(0)", "name": "Evil"}]}</script>'
    )
    if kind == "selectors":
        adapter = HtmlSelectorsAdapter()
        config = {"item": "li.r", "title": "a", "link": "a", "detail_composer": "p"}
    else:
        adapter, config = StructuredDataAdapter(), {}
    config["search_url"] = "{site}/list?q={query}"

    hits, _website, _site = await search(engine, adapter, config, list=Answer(body=listing))

    assert [(hit.title, hit.complete) for hit in hits] == [("Evil", False)]


async def test_selectors_without_a_product_page_are_complete(engine: AsyncEngine) -> None:
    config = {name: value for name, value in SELECTORS.items() if not name.startswith("detail_")}

    hits, _website, _site = await search(engine, HtmlSelectorsAdapter(), config, limit=1)

    assert [hit.complete for hit in hits] == [True]
