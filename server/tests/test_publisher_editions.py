"""Editions of works, work assignments in the review list and products confirmed by an
identifier (spec: publishers; change publisher-editions 2.2 and 2.3)."""

import asyncio
import json
import uuid
from collections.abc import AsyncIterator

import pytest
from anthology_fake_publisher.catalogue import PIECES

from anthology.core.config import Settings
from anthology.search import index
from anthology.search import service as search
from tests.import_helpers import run_job
from tests.publisher_editions_helpers import Env, environment
from tests.ws_helpers import ws_connect

pytestmark = pytest.mark.usefixtures("clean_db")

PIECE = PIECES[0]
TITLE = PIECE.title


@pytest.fixture
async def env(settings: Settings, engine) -> AsyncIterator[Env]:
    async with environment(settings) as env:
        yield env


def proposal(entry) -> dict:
    return json.loads(entry.proposal_json)


def evidence(entry) -> dict:
    return json.loads(entry.evidence_json)


async def suggested(env: Env, **values) -> tuple[uuid.UUID, object]:
    """A publisher, a work without arranger and original, searched: its one entry."""
    await env.publisher()
    work = await env.work(**values)
    assert await env.search(work) == ["found"]
    return work, await env.entry(work)


# --- suggestions ------------------------------------------------------------------------------


@pytest.mark.scenario("publishers > Publisher suggestions > Accept a suggestion")
@pytest.mark.scenario("works > Values from publishers > Accepted value")
async def test_accepting_a_suggestion(env: Env) -> None:
    work, entry = await suggested(env)
    assert proposal(entry)["fields"] == {
        "instrumentation": "Concert Band",
        "grade": "3",
        "duration_sec": 270,
    }
    assert proposal(entry)["credits"] == [
        {"name": "Ben Sample", "person_id": None, "several": False, "role": "arranger"}
    ]
    assert proposal(entry)["original"]["title"] == "Lanterns at Sea"
    assert evidence(entry)["publisher"] == "Example Winds"
    assert evidence(entry)["link"].endswith("/products/1")
    assert evidence(entry)["excerpts"]["grade"] == "educationalLevel: 3"
    await env.patch_work(work, grade="2")

    assert await env.decide(entry) == "accepted"

    assert await env.links(work) == {TITLE: "linked"}
    assert ("arranger", "Ben Sample") in await env.credits(work)
    updated = await env.get_work(work)
    assert (updated.grade, updated.instrumentation, updated.duration_sec) == (
        "2",
        "Concert Band",
        270,
    )
    original = await originals_of(env, work)
    assert [o.title for o in original] == ["Lanterns at Sea"]
    # The accepted values count as set by the editor.
    for name in ("instrumentation", "duration_sec"):
        assert await provenance(env, work, name) == ("review", uuid.UUID(env.editor.user["id"]))


async def originals_of(env: Env, work: uuid.UUID) -> list:
    from sqlalchemy import select

    from anthology.works.models import Work, WorkRelation

    async with env.sessionmaker() as session:
        return list(
            await session.scalars(
                select(Work)
                .join(WorkRelation, WorkRelation.target_work_id == Work.id)
                .where(WorkRelation.source_work_id == work)
            )
        )


async def provenance(env: Env, work: uuid.UUID, field: str) -> tuple[str, uuid.UUID | None]:
    from anthology.tagging.models import FieldProvenance

    async with env.sessionmaker() as session:
        row = await session.get(FieldProvenance, ("work", work, field))
    return row.source.value, row.set_by


@pytest.mark.scenario("publishers > Publisher suggestions > Original not in the library")
async def test_an_original_that_is_not_in_the_library_is_created(env: Env) -> None:
    work, entry = await suggested(env)
    assert proposal(entry)["original"] == {
        "title": "Lanterns at Sea",
        "work_id": None,
        "composer": {
            "name": "Ada Example",
            "person_id": proposal(entry)["original"]["composer"]["person_id"],
            "several": False,
        },
    }

    assert await env.decide(entry) == "accepted"

    [original] = await originals_of(env, work)
    assert (original.title, original.type.value) == ("Lanterns at Sea", "original")
    assert await env.credits(original.id) == [("composer", "Ada Example")]
    assert len(await env.persons("Ada Example")) == 1


@pytest.mark.scenario("publishers > Publisher suggestions > Same new original twice")
async def test_the_same_new_original_is_created_once(env: Env) -> None:
    await env.publisher()
    first, second = await env.work(), await env.work()
    for work in (first, second):
        await env.search(work)
    entries = [await env.entry(work) for work in (first, second)]
    assert [proposal(entry)["original"]["work_id"] for entry in entries] == [None, None]

    for entry in entries:
        assert await env.decide(entry) == "accepted"

    [one], [other] = await originals_of(env, first), await originals_of(env, second)
    assert one.id == other.id
    assert len(await env.persons("Ben Sample")) == 1


@pytest.mark.scenario("publishers > Publisher suggestions > Known arranger")
async def test_a_known_arranger_is_used(env: Env) -> None:
    await env.work("Another Piece", arranger="Sample, Ben")  # the person, "Last, First"
    [known] = await env.persons("Sample, Ben")
    work, entry = await suggested(env)

    [credit] = proposal(entry)["credits"]
    assert (credit["role"], credit["name"], credit["person_id"]) == (
        "arranger",
        "Sample, Ben",
        str(known.id),
    )
    assert await env.decide(entry) == "accepted"
    assert ("arranger", "Sample, Ben") in await env.credits(work)
    assert await env.persons("Ben Sample") == []
    assert len(await env.persons("Sample, Ben")) == 1


@pytest.mark.scenario("publishers > Publisher suggestions > Several persons with the name")
async def test_several_persons_with_the_name_give_a_new_one(env: Env) -> None:
    await env.work("Another Piece", arranger="Ben Sample")
    await env.work("A Third Piece", arranger="Ben Sample")
    work, entry = await suggested(env)

    [credit] = proposal(entry)["credits"]
    assert (credit["person_id"], credit["several"]) == (None, True)
    await env.decide(entry)
    assert len(await env.persons("Ben Sample")) == 3
    assert ("arranger", "Ben Sample") in await env.credits(work)


@pytest.mark.scenario("publishers > Publisher suggestions > Rejected suggestion")
async def test_a_rejection_holds_for_that_product_and_work_only(env: Env) -> None:
    work, entry = await suggested(env)

    assert await env.decide(entry, "reject") == "rejected"
    assert await env.links(work) == {TITLE: "rejected"}
    env.clock.advance(100 * 24 * 3600)
    await env.search(work)
    assert await env.entries(work) == []

    # Another product (another publisher's), and the same product for another work.
    await env.publisher("Second Winds", host="other.test")
    other = await env.work()
    await env.search(work)
    await env.search(other)
    assert [evidence(e)["publisher"] for e in await env.entries(work)] == ["Second Winds"]
    assert sorted(evidence(e)["publisher"] for e in await env.entries(other)) == [
        "Example Winds",
        "Second Winds",
    ]


@pytest.mark.scenario("publishers > Publisher suggestions > Work deleted meanwhile")
async def test_deleting_the_work_closes_its_suggestion(env: Env) -> None:
    work, entry = await suggested(env)

    await env.request("DELETE", f"/works/{work}", 204)

    [closed] = await env.entries(status=None)
    assert (closed.id, closed.status.value, closed.note) == (entry.id, "obsolete", "subject_gone")
    assert await env.links(work) == {}
    assert await env.searches(work) == {}


@pytest.mark.scenario("publishers > Publisher suggestions > Suggestions of one publisher")
async def test_suggestions_of_one_publisher_are_accepted_together(env: Env) -> None:
    first = await env.publisher()
    second = await env.publisher("Second Winds", host="other.test")
    works = [await env.work(), await env.work()]
    for work in works:
        await env.search(work)
    assert len(await env.entries()) == 4

    async with ws_connect(env.app) as ws:
        await ws.hello(env.editor.access_token)
        chosen = evidence((await env.entries())[0])["publisher_id"]
        assert chosen in (first.id.hex, second.id.hex)  # what the client filters by
        meta = await ws.subscribe("r", "review.items", end=10, source=first.id.hex)
        assert meta["data"]["total"] == 2
        assert meta["data"]["counters"] == {"status.open": 2, "type.work_assignment": 2}

    response = await env.request(
        "POST",
        "/review/decisions",
        200,
        rule={"source": first.id.hex},
        decision="accept",
    )
    assert response.json()["selected"] == 2
    await run_job(env.app, uuid.UUID(response.json()["job_id"]))

    by_publisher = {
        (evidence(e)["publisher"], e.status.value) for e in await env.entries(status=None)
    }
    assert by_publisher == {("Example Winds", "accepted"), ("Second Winds", "open")}
    assert second


@pytest.mark.scenario("works > Review list > Medium-confidence candidate")
async def test_a_medium_confidence_candidate_waits_for_a_decision(env: Env) -> None:
    work, entry = await suggested(env)
    assert entry.confidence.value == "medium"
    assert await env.links(work) == {}
    env.clock.advance(100 * 24 * 3600)
    await env.daily()
    assert [e.id for e in await env.entries(work)] == [entry.id]
    assert await env.links(work) == {}

    assert await env.decide(entry) == "accepted"
    assert await env.links(work) == {TITLE: "linked"}


async def test_obsolete_when_linked_meanwhile(env: Env) -> None:
    from anthology.publishers import editions
    from anthology.publishers.models import LinkOrigin

    work, entry = await suggested(env)
    [publication] = await env.publications()
    async with env.sessionmaker() as session, session.begin():
        await editions.add_link(session, publication.id, work, LinkOrigin.IDENTIFIER, user_id=None)

    assert await env.decide(entry) == "obsolete"
    [closed] = await env.entries(status=None)
    assert closed.note == "source_changed"


async def test_an_original_that_would_close_a_cycle_is_left_out(env: Env) -> None:
    work, entry = await suggested(env)
    original = await env.work("Lanterns at Sea", type="original")
    await env.request(
        "POST", f"/works/{original}/relations", 201, target_id=str(work), type="arrangement_of"
    )

    assert await env.decide(entry) == "accepted"

    assert await originals_of(env, work) == []
    assert await env.links(work) == {TITLE: "linked"}


async def test_an_original_found_in_the_library(env: Env) -> None:
    original = await env.work("Lanterns at Sea", type="original")
    work, entry = await suggested(env)

    assert proposal(entry)["original"]["work_id"] == str(original)
    await env.decide(entry)
    assert [o.id for o in await originals_of(env, work)] == [original]


async def test_persons_deleted_meanwhile_are_looked_up_by_name(env: Env) -> None:
    other = await env.work("Another Piece", arranger="Ben Sample")
    work, entry = await suggested(env)
    assert proposal(entry)["credits"][0]["person_id"] is not None
    await env.request("DELETE", f"/works/{other}", 204)  # removes the person

    assert await env.decide(entry) == "accepted"
    assert ("arranger", "Ben Sample") in await env.credits(work)


# --- editions ---------------------------------------------------------------------------------


async def confirmed(env: Env, **values) -> uuid.UUID:
    """A publisher and an arrangement with the ISWC of the fake's first piece."""
    await env.publisher()
    return await env.work(iswc=PIECE.iswc, **values)


@pytest.mark.scenario("publishers > Products confirmed by an identifier > Same ISWC")
@pytest.mark.scenario("works > Values from publishers > Automatic value")
async def test_a_product_with_the_iswc_is_linked(env: Env) -> None:
    work = await confirmed(env)

    await env.search(work)

    assert await env.links(work) == {TITLE: "linked"}
    updated = await env.get_work(work)
    assert (updated.grade, updated.duration_sec) == ("3", 270)
    [entry] = await env.entries(work)
    assert proposal(entry)["link"] is False
    assert [c["name"] for c in proposal(entry)["credits"]] == ["Ben Sample"]
    assert entry.confidence.value == "high"
    assert ("arranger", "Ben Sample") not in await env.credits(work)
    assert await provenance(env, work, "duration_sec") == ("publisher", None)
    await env.patch_work(work, duration_sec=200)
    assert (await env.get_work(work)).duration_sec == 200


@pytest.mark.scenario("publishers > Products confirmed by an identifier > Nothing to add")
async def test_a_confirmed_product_with_nothing_to_add(env: Env) -> None:
    original = await env.work("Lanterns at Sea", type="original")
    work = await confirmed(env, arranger="Ben Sample")
    await env.request(
        "POST", f"/works/{work}/relations", 201, target_id=str(original), type="arrangement_of"
    )

    await env.search(work)

    assert await env.links(work) == {TITLE: "linked"}
    assert await env.entries(status=None) == []


@pytest.mark.scenario("publishers > Products confirmed by an identifier > Cleared field")
async def test_a_cleared_field_stays_empty(env: Env) -> None:
    work = await confirmed(env, grade="4")
    await env.patch_work(work, grade=None)

    await env.search(work)

    assert await env.links(work) == {TITLE: "linked"}
    assert (await env.get_work(work)).grade is None


@pytest.mark.scenario("publishers > Products confirmed by an identifier > Rejected before")
async def test_a_rejected_product_stays_unlinked_although_the_iswc_confirms_it(env: Env) -> None:
    work, entry = await suggested(env)
    await env.decide(entry, "reject")
    await env.patch_work(work, iswc=PIECE.iswc)
    env.clock.advance(100 * 24 * 3600)

    await env.search(work)

    assert await env.links(work) == {TITLE: "rejected"}
    assert await env.entries(work) == []


@pytest.mark.scenario("publishers > Products confirmed by an identifier > Addition rejected")
async def test_rejected_additions_keep_the_edition(env: Env) -> None:
    work = await confirmed(env)
    await env.search(work)
    [entry] = await env.entries(work)

    assert await env.decide(entry, "reject") == "rejected"

    assert await env.links(work) == {TITLE: "linked"}
    assert await env.credits(work) == [("composer", "Ada Example")]
    env.clock.advance(100 * 24 * 3600)
    await env.search(work)
    assert await env.entries(work) == []


async def test_a_confirmation_replaces_the_open_suggestion(env: Env) -> None:
    work, entry = await suggested(env)
    await env.patch_work(work, iswc=PIECE.iswc)

    await env.search(work)

    assert await env.links(work) == {TITLE: "linked"}
    [additions] = await env.entries(work)
    assert proposal(additions)["link"] is False
    [old] = await env.entries(work, status="obsolete")
    assert old.id == entry.id


@pytest.mark.scenario("publishers > Editions of works > Found again")
async def test_a_product_found_again_is_updated(env: Env) -> None:
    work, entry = await suggested(env)
    await env.decide(entry)
    env.fake.answer(
        "/products/1",
        body=(await env.fake_page()).replace('"educationalLevel": "3"', '"educationalLevel": "5"'),
    )
    env.clock.advance(100 * 24 * 3600)

    await env.search(work)

    [publication] = await env.publications()
    assert publication.grade == "5"
    assert await env.links(work) == {TITLE: "linked"}
    assert await env.entries(work) == []


async def test_a_product_with_another_address_is_recognised_by_its_number(env: Env) -> None:
    work, entry = await suggested(env)
    page = await env.fake_page()
    env.fake.answer(
        "/search",
        body='<script type="application/ld+json">{"@type": "ItemList", "itemListElement": '
        '[{"url": "/moved/1"}]}</script>',
    )
    env.fake.answer("/moved/1", body=page)
    env.clock.advance(100 * 24 * 3600)

    await env.search(work)

    [publication] = await env.publications()
    assert publication.link.endswith("/moved/1")
    # One open entry, with the new address.
    [current] = await env.entries(work)
    assert evidence(current)["link"].endswith("/moved/1")
    assert current.id != entry.id


@pytest.mark.scenario("publishers > Editions of works > Product with two works")
async def test_a_product_can_be_the_edition_of_two_works(env: Env) -> None:
    await env.publisher()
    works = [await env.work(), await env.work()]
    for work in works:
        await env.search(work)
        await env.decide(await env.entry(work))

    [publication] = await env.publications()
    for work in works:
        assert await env.links(work) == {publication.title: "linked"}


async def accepted(env: Env) -> tuple[uuid.UUID, uuid.UUID]:
    work, entry = await suggested(env)
    await env.decide(entry)
    [publication] = await env.publications()
    return work, publication.id


@pytest.mark.scenario("publishers > Editions of works > Unlinked edition")
async def test_an_unlinked_edition_is_not_linked_again(env: Env) -> None:
    work, publication = await accepted(env)
    before = (await env.get_work(work), await env.credits(work))

    await env.request("DELETE", f"/works/{work}/editions/{publication}", 204)
    env.clock.advance(100 * 24 * 3600)
    await env.search(work)

    assert await env.links(work) == {TITLE: "unlinked"}
    assert await env.entries(work) == []
    after = (await env.get_work(work), await env.credits(work))
    assert (before[0].grade, before[1]) == (after[0].grade, after[1])


@pytest.mark.scenario("publishers > Editions of works > Unlinking refused for listeners")
async def test_listeners_cannot_unlink(env: Env) -> None:
    work, publication = await accepted(env)

    await env.request("DELETE", f"/works/{work}/editions/{publication}", 403, user=env.listener)

    assert await env.links(work) == {TITLE: "linked"}


@pytest.mark.scenario("publishers > Editions of works > Unlinking undone")
async def test_unlinking_can_be_undone(env: Env) -> None:
    work, publication = await accepted(env)
    await env.request("DELETE", f"/works/{work}/editions/{publication}", 204)

    await env.request("PUT", f"/works/{work}/editions/{publication}", 204)

    assert await env.links(work) == {TITLE: "linked"}


async def test_unlinking_what_is_no_edition(env: Env) -> None:
    work, entry = await suggested(env)
    [publication] = await env.publications()
    path = f"/works/{work}/editions/{publication.id}"

    await env.request("PUT", path, 404)  # never was a link
    await env.request("DELETE", path, 404)
    await env.decide(entry, "reject")
    await env.request("PUT", path, 404)  # a rejection is none either
    await env.request("DELETE", f"/works/{uuid.uuid4()}/editions/{publication.id}", 404)


async def test_unlinking_closes_the_open_additions(env: Env) -> None:
    work = await confirmed(env)
    await env.search(work)
    [entry] = await env.entries(work)
    [publication] = await env.publications()

    await env.request("DELETE", f"/works/{work}/editions/{publication.id}", 204)

    [closed] = await env.entries(work, status=None)
    assert (closed.id, closed.status.value) == (entry.id, "obsolete")


# --- the publisher ----------------------------------------------------------------------------


@pytest.mark.scenario("publishers > Publisher registry > Editions of a deleted publisher")
async def test_editions_of_a_deleted_publisher(env: Env) -> None:
    publisher = await env.publisher()
    linked, open_ = await env.work(), await env.work()
    for work in (linked, open_):
        await env.search(work)
    await env.decide(await env.entry(linked))

    await env.request("DELETE", f"/publishers/{publisher.id}", 204, user=env.admin)

    [publication] = await env.publications()
    assert (publication.publisher_id, publication.publisher_name) == (None, "Example Winds")
    assert await env.links(linked) == {TITLE: "linked"}
    [suggestion] = await env.entries(open_, status=None)
    assert suggestion.status.value == "obsolete"


@pytest.mark.scenario("publishers > Publisher registry > Deleted publisher registered again")
async def test_a_publisher_registered_again_takes_over_its_editions(env: Env) -> None:
    publisher = await env.publisher()
    work, entry = await suggested_at(env, publisher)
    await env.decide(entry)
    await env.request("DELETE", f"/publishers/{publisher.id}", 204, user=env.admin)

    again = await env.publisher("Example Winds Again")
    env.clock.advance(100 * 24 * 3600)
    await env.search(work)

    [publication] = await env.publications()
    assert (publication.publisher_id, publication.publisher_name) == (
        again.id,
        "Example Winds Again",
    )
    assert await env.links(work) == {TITLE: "linked"}
    assert await env.entries(work) == []


async def suggested_at(env: Env, publisher) -> tuple[uuid.UUID, object]:
    work = await env.work()
    await env.search(work)
    return work, await env.entry(work)


# --- at the same time (row locks: PostgreSQL only) ----------------------------------------------


def postgresql_only(env: Env) -> None:
    if env.app.state.settings.is_sqlite:
        pytest.skip("SQLite has one writer and no row locks")


async def two_entries(env: Env) -> list:
    await env.publisher()
    works = [await env.work(), await env.work()]
    for work in works:
        await env.search(work)
    return [(work, await env.entry(work)) for work in works]


async def test_two_decisions_at_the_same_time_create_the_original_once(env: Env) -> None:
    postgresql_only(env)
    (first, one), (second, other) = await two_entries(env)

    statuses = await asyncio.gather(
        *(env.app.state.reviewer.decide(entry.id, "accept", user_id=None) for entry in (one, other))
    )

    assert [status.value for status in statuses] == ["accepted", "accepted"]
    [original], [same] = await originals_of(env, first), await originals_of(env, second)
    assert original.id == same.id
    assert len(await env.persons("Ben Sample")) == 1


async def test_deleting_a_work_while_another_suggestion_is_accepted(env: Env) -> None:
    postgresql_only(env)
    (first, _), (second, other) = await two_entries(env)

    status, _response = await asyncio.gather(
        env.app.state.reviewer.decide(other.id, "accept", user_id=None),
        env.request("DELETE", f"/works/{first}", 204),
    )

    assert status.value == "accepted"
    assert await env.links(second) == {TITLE: "linked"}
    assert sorted(e.status.value for e in await env.entries(status=None)) == [
        "accepted",
        "obsolete",
    ]


# --- the search filter ------------------------------------------------------------------------


async def found(env: Env, query: str) -> set[uuid.UUID]:
    async with env.sessionmaker() as session:
        return set(await search.find(session, query, "work"))


async def edition_of(env: Env, publisher_name: str, host: str) -> tuple[uuid.UUID, uuid.UUID]:
    """A new work with an accepted edition of a new publisher: work and publisher ID."""
    publisher = await env.publisher(publisher_name, host=host)
    work = await env.work()
    await env.search(work)
    [entry] = [e for e in await env.entries(work) if evidence(e)["publisher"] == publisher_name]
    await env.decide(entry)
    return work, publisher.id


@pytest.mark.scenario("search > Publisher filter > Works of a publisher")
async def test_the_filter_finds_the_works_of_a_publisher(env: Env) -> None:
    work, _ = await edition_of(env, "Nordverlag", "fake.test")
    await env.work()  # without an edition

    assert await found(env, "publisher:Nordverlag") == {work}
    assert await found(env, 'publisher:"nordverlag" grade:3') == {work}
    assert await found(env, "publisher:Suedverlag") == set()


@pytest.mark.scenario("search > Publisher filter > Edition linked")
async def test_the_filter_follows_links(env: Env) -> None:
    work, _ = await edition_of(env, "Nordverlag", "fake.test")
    [publication] = await env.publications()
    assert await found(env, "publisher:Nordverlag") == {work}

    await env.request("DELETE", f"/works/{work}/editions/{publication.id}", 204)
    assert await found(env, "publisher:Nordverlag") == set()
    await env.request("PUT", f"/works/{work}/editions/{publication.id}", 204)
    assert await found(env, "publisher:Nordverlag") == {work}


@pytest.mark.scenario("publishers > Publisher registry > Publisher renamed")
async def test_renaming_renames_the_editions(env: Env) -> None:
    work, publisher = await edition_of(env, "Nordverlag", "fake.test")

    await env.request("PATCH", f"/publishers/{publisher}", 200, user=env.admin, name="Suedverlag")

    async with ws_connect(env.app) as ws:
        await ws.hello(env.listener.access_token)
        await ws.subscribe("s", "publishers.editions", work_id=str(work))
        [edition] = await ws.rows("s", 1)
    assert edition["publisher"] == "Suedverlag"
    assert await found(env, "publisher:Suedverlag") == {work}
    assert await found(env, "publisher:Nordverlag") == set()


async def test_a_deleted_publisher_is_still_found(env: Env) -> None:
    work, publisher = await edition_of(env, "Nordverlag", "fake.test")

    await env.request("DELETE", f"/publishers/{publisher}", 204, user=env.admin)

    assert await found(env, "publisher:Nordverlag") == {work}
    async with env.sessionmaker() as session, session.begin():
        await session.run_sync(index.rebuild_all)
    assert await found(env, "publisher:Nordverlag") == {work}
