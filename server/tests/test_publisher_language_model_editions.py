"""What a product read by a language model does with works and editions (change
publisher-adapters-core-split 3.4; spec: publishers, Products read by a language model)."""

import json
import uuid
from collections.abc import AsyncIterator

import pytest

from anthology.core.config import Settings
from anthology.publishers.models import SearchOutcome
from tests.publisher_model_helpers import ModelEnv, model_environment, product_page, results_page

pytestmark = pytest.mark.usefixtures("clean_db")

ISWC = "T-034.524.680-1"
ISMN = "9790001140805"
LINES = {"Arranger": "Ben Sample", "Grade": "3"}


@pytest.fixture
async def shop(settings: Settings, engine) -> AsyncIterator[ModelEnv]:
    async with model_environment(settings) as found:
        yield found


def structured(title: str = "Harbor Lights", extra: dict | None = None, **about) -> str:
    """A product page whose structured data says enough."""
    data = {
        "@type": "Product",
        "name": title,
        "about": {"@type": "MusicComposition", "name": title, "arranger": "Ben Sample", **about},
        **(extra or {}),
    }
    head = f'<script type="application/ld+json">{json.dumps(data)}</script>'
    return product_page(title, head=head)


def listed(shop: ModelEnv, path: str = "/item/1", at: str = "/find") -> None:
    shop.env.fake.answer(at, body=results_page(("Harbor Lights", path), link_class="title"))


def page(shop: ModelEnv, path: str = "/item/1", body: str | None = None, **lines) -> None:
    body = body or product_page("Harbor Lights", **(lines or LINES))
    shop.env.fake.answer(path, body=body)


async def publisher(shop: ModelEnv, name: str = "Plain Winds", **values):
    listed(shop)
    return await shop.publisher(name, result_link="a.title", **values)


async def work(shop: ModelEnv, **values) -> uuid.UUID:
    return await shop.env.work(**{"composer": None, "arranger": "Ben Sample"} | values)


async def search(shop: ModelEnv, work_id: uuid.UUID) -> None:
    """Search again, with the pages requested anew."""
    shop.env.clock.advance(31 * 24 * 3600)
    await shop.search(work_id)


async def one(shop: ModelEnv):
    [found] = await shop.env.publications()
    return found


@pytest.mark.scenario("publishers > Matching products > Read by a language model")
async def test_a_model_read_product_matches_with_medium_confidence(shop: ModelEnv) -> None:
    await publisher(shop)
    page(shop)
    work_id = await work(shop)

    await search(shop, work_id)

    [entry] = await shop.env.entries(work_id)
    assert (entry.origin, entry.confidence) == ("llm", "medium")


@pytest.mark.scenario("publishers > Products read by a language model > Same ISWC read by a model")
async def test_an_equal_iswc_read_by_a_model_is_only_suggested(shop: ModelEnv) -> None:
    await publisher(shop)
    page(shop, ISWC=ISWC, **LINES)
    work_id = await work(shop, iswc=ISWC)

    await search(shop, work_id)

    [entry] = await shop.env.entries(work_id)
    assert (entry.origin, entry.confidence) == ("llm", "medium")
    assert await shop.env.links(work_id) == {}
    assert (await shop.env.get_work(work_id)).grade is None


@pytest.mark.scenario("publishers > Products read by a language model > Suggestion accepted")
async def test_an_accepted_suggestion(shop: ModelEnv) -> None:
    await publisher(shop)
    page(shop)
    work_id = await work(shop)
    await search(shop, work_id)

    await shop.env.decide(await shop.env.entry(work_id))

    assert await shop.env.links(work_id) == {"Harbor Lights": "linked"}
    assert (await shop.env.get_work(work_id)).grade == "3"


@pytest.mark.scenario("publishers > Products read by a language model > Linked edition")
async def test_a_model_does_not_change_a_linked_edition(shop: ModelEnv) -> None:
    await publisher(shop)
    page(shop)
    work_id = await work(shop)
    await search(shop, work_id)
    await shop.env.decide(await shop.env.entry(work_id))
    page(shop, Arranger="Ben Sample", Grade="5")

    await search(shop, work_id)

    assert (await one(shop)).grade == "3"
    assert await shop.env.entries(work_id) == []


@pytest.mark.scenario("publishers > Products read by a language model > Open suggestion")
async def test_a_model_does_not_change_a_suggestion_from_structured_data(shop: ModelEnv) -> None:
    await publisher(shop)
    page(shop, body=structured(educationalLevel="2"))
    work_id = await work(shop)
    await search(shop, work_id)
    [before] = await shop.env.entries(work_id)
    page(shop, Arranger="Ben Sample", Grade="5")

    await search(shop, work_id)

    [after] = await shop.env.entries(work_id)
    assert (after.id, after.proposal_json) == (before.id, before.proposal_json)
    assert after.origin == "publisher"
    assert (await one(shop)).grade == "2"


@pytest.mark.scenario("publishers > Products read by a language model > Better data later")
async def test_structured_data_replaces_a_suggestion_of_a_model(shop: ModelEnv) -> None:
    await publisher(shop)
    page(shop, Arranger="Ben Sample", Grade="5", Duration="3:00")
    work_id = await work(shop)
    await search(shop, work_id)
    [before] = await shop.env.entries(work_id)
    page(shop, body=structured(educationalLevel="2"))

    await search(shop, work_id)

    [after] = await shop.env.entries(work_id)
    assert after.id != before.id and after.origin == "publisher"
    assert '"2"' in after.proposal_json and '"5"' not in after.proposal_json
    stored = await one(shop)
    # What only the model had read is gone.
    assert (stored.from_model, stored.grade, stored.duration_sec) == (False, "2", None)


@pytest.mark.scenario("publishers > Products read by a language model > Sparse data later")
async def test_an_ismn_of_a_model_is_removed(shop: ModelEnv) -> None:
    await publisher(shop)
    page(shop, ISMN=ISMN, **LINES)
    work_id = await work(shop)
    await search(shop, work_id)
    assert (await one(shop)).ismn == ISMN
    page(shop, body=structured())

    await search(shop, work_id)

    assert (await one(shop)).ismn is None


@pytest.mark.scenario("publishers > Products read by a language model > ISMN read by a model")
async def test_an_ismn_read_by_a_model_confirms_nothing(shop: ModelEnv) -> None:
    await publisher(shop)
    page(shop, ISMN=ISMN, **LINES)
    work_id = await work(shop)
    await search(shop, work_id)
    await shop.env.decide(await shop.env.entry(work_id))
    listed(shop, "/other/1", at="/find2")
    page(shop, "/other/1", body=structured(extra={"gtin13": ISMN}))
    website = shop.env.fake.website.replace("fake.test", "other.test")
    other = await shop.publisher(
        "Other Winds", host="other.test", search_url=f"{website}/find2?q={{query}}"
    )

    await search(shop, work_id)

    [entry] = await shop.env.entries(work_id)
    assert entry.origin == "publisher"
    links = [p for p in await shop.env.publications() if p.publisher_id == other.id]
    assert [p.ismn for p in links] == [ISMN]
    assert list((await shop.env.links(work_id)).values()) == ["linked"]


async def decided_edition(shop: ModelEnv, **lines) -> uuid.UUID:
    """A work whose edition at /item/1 was accepted."""
    await publisher(shop)
    page(shop, **lines)
    work_id = await work(shop)
    await search(shop, work_id)
    await shop.env.decide(await shop.env.entry(work_id))
    return work_id


@pytest.mark.scenario(
    "publishers > Products read by a language model > Known under another address"
)
async def test_a_product_known_under_another_address(shop: ModelEnv) -> None:
    work_id = await decided_edition(shop, Order_number="FP-1", **LINES)
    listed(shop, "/item/9")
    page(shop, "/item/9", Order_number="FP-1", **LINES)

    await search(shop, work_id)

    assert len(await shop.env.publications()) == 1
    assert await shop.env.entries(work_id) == []
    [row] = (await shop.env.searches(work_id)).values()
    assert row.outcome == SearchOutcome.FOUND


@pytest.mark.scenario("publishers > Products read by a language model > Other instrumentation")
async def test_another_instrumentation_with_another_number_is_suggested(shop: ModelEnv) -> None:
    work_id = await decided_edition(
        shop, Order_number="FP-1", Instrumentation="Concert Band", **LINES
    )
    listed(shop, "/item/2")
    page(shop, "/item/2", Order_number="FP-2", Instrumentation="Brass Band", **LINES)

    await search(shop, work_id)

    [entry] = await shop.env.entries(work_id)
    assert entry.origin == "llm"


@pytest.mark.parametrize(
    ("instrumentation", "suggested"), [("Concert Band", 0), ("Brass Band", 1), (None, 0)]
)
async def test_without_order_numbers_title_arranger_and_instrumentation_decide(
    shop: ModelEnv, instrumentation: str | None, suggested: int
) -> None:
    work_id = await decided_edition(shop, Instrumentation="Concert Band", **LINES)
    listed(shop, "/item/2")
    lines = LINES | ({"Instrumentation": instrumentation} if instrumentation else {})
    page(shop, "/item/2", **lines)

    await search(shop, work_id)

    assert len(await shop.env.entries(work_id)) == suggested


async def test_one_product_waiting_for_two_works(shop: ModelEnv) -> None:
    await publisher(shop)
    page(shop)
    first, second = await work(shop), await work(shop)
    await search(shop, first)
    await search(shop, second)
    assert [(await shop.env.entry(w)).origin for w in (first, second)] == ["llm", "llm"]
    page(shop, body=structured(educationalLevel="2"))

    await search(shop, first)
    await search(shop, second)

    # The publication is no longer read by a model after the first; the entry of the second is
    # still the model's and is made again.
    assert [(await shop.env.entry(w)).origin for w in (first, second)] == ["publisher"] * 2


async def test_a_rejected_suggestion_is_not_made_again(shop: ModelEnv) -> None:
    await publisher(shop)
    page(shop)
    work_id = await work(shop)
    await search(shop, work_id)
    await shop.env.decide(await shop.env.entry(work_id), "reject")

    await search(shop, work_id)
    listed(shop, "/item/9")
    page(shop, "/item/9")
    await search(shop, work_id)

    assert await shop.env.entries(work_id) == []


async def test_an_edition_of_a_deleted_publisher(shop: ModelEnv) -> None:
    first = await publisher(shop)
    page(shop)
    work_id = await work(shop)
    await search(shop, work_id)
    await shop.env.decide(await shop.env.entry(work_id))
    await shop.env.request("DELETE", f"/publishers/{first.id}", 204, user=shop.env.admin)
    again = await publisher(shop)
    page(shop, Arranger="Ben Sample", Grade="5")

    await search(shop, work_id)

    stored = await one(shop)
    assert (stored.publisher_id, stored.grade) == (again.id, "3")
    assert await shop.env.entries(work_id) == []
