"""Publishers with a catalogue file: their gate, the import, the search in the catalogue and
what follows an import (spec: publishers, Catalogue file, Catalogue import, Searching a
catalogue, After a catalogue import; change publisher-catalogue-import 2.1, 2.3 to 2.6)."""

import asyncio
import json
import os
import time
import uuid
from collections.abc import AsyncIterator

import pytest
from sqlalchemy import select

from anthology.core.changes import AuditLog, ChangeLog
from anthology.core.config import Settings
from anthology.db.trigrams import similarity
from anthology.jobs import service as jobs
from anthology.jobs.handlers import ItemContext
from anthology.publishers import importing, spreadsheet
from anthology.publishers.adapters.base import Query
from anthology.publishers.errors import Refused
from anthology.publishers.models import Publication, PublisherCatalogue, PublisherSearch
from anthology.review import service as review
from anthology.review.models import ReviewType
from tests.catalogue_helpers import (
    HEADINGS,
    Band,
    active_band,
    csv_file,
    row,
    xlsx_file,
)
from tests.import_helpers import context
from tests.publisher_editions_helpers import API, Env, environment
from tests.users_helpers import create_user, login

pytestmark = pytest.mark.usefixtures("clean_db")

TITLE = "Harbor Lights"


@pytest.fixture
async def env(settings: Settings, engine) -> AsyncIterator[Env]:
    async with environment(settings) as env:
        yield env


def proposal(entry) -> dict:
    return json.loads(entry.proposal_json)


async def searched(env: Env, rows: list, **work) -> tuple[Band, uuid.UUID]:
    """A work, and an active band archive with these rows searched for it."""
    work_id = await env.work(**work)
    band = await active_band(env, rows)
    assert await band.search_catalogue() is not None
    return band, work_id


async def publication(env: Env, title: str = TITLE) -> Publication:
    [found] = [p for p in await env.publications() if p.title == title]
    return found


async def reimport(env: Env, band: Band, rows: list, headings=HEADINGS, **values) -> None:
    env.clock.advance(60)
    assert await band.import_file(csv_file(rows, headings), **values) == ["done"]
    await band.search_catalogue()


# --- the publisher and its gate ---------------------------------------------------------------


@pytest.mark.scenario("publishers > Catalogue file > Own archive")
@pytest.mark.scenario("publishers > Activation gate > Catalogue without terms")
@pytest.mark.scenario("publishers > Automatic publisher search > Catalogue activated")
@pytest.mark.scenario("publishers > Searching a catalogue > Found in the catalogue")
async def test_a_bands_own_archive(env: Env) -> None:
    work = await env.work()
    band = await Band.create(env)
    assert (await band.publisher()).website is None
    assert await band.import_file(csv_file([row()])) == ["done"]
    assert (await band.test_search())["state"] == "ok"

    activated = await band.activate()
    assert (activated["status"], activated["terms_confirmed_at"]) == ("active", None)
    assert await band.search_catalogue() == ["searched"]

    entry = await env.entry(work)
    assert proposal(entry)["fields"] == {
        "instrumentation": "Concert Band",
        "grade": "3",
        "duration_sec": 270,
    }
    product = await publication(env)
    assert (product.order_number, product.grade) == ("EX-1", "3")
    assert product.fetched_at == (await band.state_row(env)).imported_at
    assert env.fake.site.paths == []


async def _state_row(self: Band, env: Env) -> PublisherCatalogue:
    async with env.sessionmaker() as session:
        return await session.get_one(PublisherCatalogue, self.uuid)


Band.state_row = _state_row


async def test_a_catalogue_publisher_with_a_website_requests_nothing(env: Env) -> None:
    band = await Band.create(env, website=env.fake.website)
    assert await band.import_file(csv_file([row()])) == ["done"]

    client = env.access.client(band.uuid, env.fake.website, 60, adapter_type="catalogue_file")
    with pytest.raises(Refused) as refused:
        await client.get(f"{env.fake.website}/products/1")
    assert refused.value.code == "not_queried"
    assert [hit.title for hit in await client.catalogue(Query(TITLE), 5)] == [TITLE]

    queried = env.access.client(band.uuid, env.fake.website, 60, adapter_type="structured_data")
    with pytest.raises(Refused) as refused:
        await queried.catalogue(Query(TITLE), 5)
    assert refused.value.code == "no_catalogue"
    assert env.fake.site.paths == []


@pytest.mark.scenario("publishers > Catalogue file > No file yet")
async def test_without_a_file_there_is_no_test_and_no_activation(env: Env) -> None:
    band = await Band.create(env)

    started = await env.request("POST", f"{band.path}/test", 409, user=env.admin, title=TITLE)
    assert started.json()["detail"] == "no_catalogue"
    assert (await band.activate(409))["detail"] == "no_catalogue"
    assert (await band.state())["file_name"] is None


@pytest.mark.scenario("publishers > Catalogue file > Website needed")
async def test_a_queried_adapter_needs_a_website(env: Env) -> None:
    config = {"search_url": f"{env.fake.website}/search?q={{query}}"}
    for website in (None, "", "  "):
        response = await env.request(
            "POST",
            "/publishers",
            422,
            user=env.admin,
            name="No Site",
            adapter_type="structured_data",
            adapter_config=config,
            website=website,
        )
        assert response.json()["detail"] == {
            "code": "invalid_config",
            "field": "website",
            "reason": "required",
        }
    publisher = await env.publisher()
    response = await env.request(
        "PATCH", f"/publishers/{publisher.id}", 422, user=env.admin, website=None
    )
    assert response.json()["detail"]["field"] == "website"


@pytest.mark.scenario("publishers > Activation gate > From a catalogue to a website")
async def test_changing_to_a_queried_adapter(env: Env) -> None:
    band = await Band.create(env, website=env.fake.website)
    assert await band.import_file(csv_file([row()])) == ["done"]
    await band.test_and_activate()

    changed = await env.request(
        "PATCH",
        band.path,
        200,
        user=env.admin,
        adapter_type="structured_data",
        adapter_config={"search_url": f"{env.fake.website}/search?q={{query}}"},
    )
    assert changed.json()["active"] is False
    assert (await band.activate(409))["detail"] == "test_required"
    assert (await band.test_search("Harbor Lights"))["state"] == "ok"
    assert (await band.activate(409))["detail"] == "terms_required"
    confirmed = await env.request(
        "POST", f"{band.path}/activate", 200, user=env.admin, terms_confirmed=True
    )
    assert confirmed.json()["status"] == "active"
    assert await band.product_count() == 1  # the catalogue is kept


@pytest.mark.scenario("publishers > Catalogue file > Link to another site")
async def test_links_to_another_site_are_left_out(env: Env) -> None:
    headings = [*HEADINGS, "Link"]
    rows = [
        [*row(), "https://elsewhere.example/p/1"],
        [*row("Second Piece", number="EX-2"), "/shop/2"],
    ]
    first = await env.work()
    second = await env.work("Second Piece")
    band = await Band.create(env, website=env.fake.website)
    assert await band.import_file(csv_file(rows, headings)) == ["done"]
    await band.test_and_activate()
    await band.search_catalogue()

    assert await band.product_count() == 2
    for work in (first, second):
        assert proposal(await env.entry(work, TITLE if work == first else "Second Piece"))
    for work, title in ((first, TITLE), (second, "Second Piece")):
        await env.decide(await env.entry(work, title))
    assert await env.links(first) == {TITLE: "linked"}
    assert (await publication(env)).link is None
    assert (await publication(env, "Second Piece")).link == f"{env.fake.website}/shop/2"

    # Without the website no link stays.
    await env.request("PATCH", band.path, 200, user=env.admin, website=None)
    assert [p.link for p in await env.publications()] == [None, None]


async def test_deleting_the_publisher_deletes_its_catalogue(env: Env) -> None:
    band, _work = await searched(env, [row()])
    await band.upload(csv_file([row()]))

    await env.request("DELETE", band.path, 204, user=env.admin)

    assert await band.product_count() == 0
    assert list(env.access.uploads.glob(f"{band.uuid.hex}-*")) == []


# --- upload, preview and import ---------------------------------------------------------------


@pytest.mark.scenario("publishers > Catalogue import > Columns suggested")
async def test_the_columns_are_suggested(env: Env) -> None:
    band = await Band.create(env)
    content = xlsx_file(
        (
            "List",
            [
                ["Music House"],
                ["Main Street 1"],
                ["Titel", "Komponist", "Arrangeur", "Bestellnummer"],
                [TITLE, "Ada Example", "Ben Sample", 4711],
            ],
        )
    )
    upload = await band.upload(content, "C:\\lists\\archive.xlsx")
    preview = await band.preview(upload["upload"])

    assert upload["file_name"] == preview["file_name"] == "archive.xlsx"
    assert (preview["sheets"], preview["sheet"]) == (["List"], "List")
    assert preview["heading_row"] == 3
    assert preview["columns"] == {
        "title": 0,
        "composers": 1,
        "arrangers": 2,
        "order_number": 3,
    }
    assert preview["rows"][3] == [TITLE, "Ada Example", "Ben Sample", "4711"]
    assert (await band.preview(upload["upload"], heading_row=1))["columns"] == {}


@pytest.mark.scenario("publishers > Catalogue import > Assignment remembered")
async def test_the_assignment_is_remembered(env: Env) -> None:
    band = await Band.create(env)
    headings = ["Titel", "Ref"]
    assigned = {"title": 0, "order_number": 1}
    await band.import_file(csv_file([[TITLE, "A-1"]], headings), columns=assigned)
    await band.test_and_activate()

    upload = (await band.upload(csv_file([["New Piece", "A-2"]], headings)))["upload"]
    assert (await band.preview(upload))["columns"] == assigned
    job = await band.start(upload)
    assert await env.run(job["job_id"]) == ["done"]
    assert (await band.publisher()).active


@pytest.mark.scenario("publishers > Catalogue import > Other assignment")
async def test_another_assignment_needs_a_new_test(env: Env) -> None:
    band = await Band.create(env)
    await band.import_file(csv_file([row()]))
    await band.test_and_activate()

    await band.import_file(csv_file([row()]), columns={"title": 0, "order_number": 3})

    assert not (await band.publisher()).active
    assert (await band.activate(409))["detail"] == "test_required"
    await band.test_and_activate()
    assert (await band.publisher()).active


@pytest.mark.scenario("publishers > Catalogue import > Rows left out")
async def test_rows_left_out_are_reported(env: Env) -> None:
    band = await Band.create(env)
    rows = [row(), row(title=""), row(), row("Second Piece", number="EX-2")]

    assert await band.import_file(csv_file(rows)) == ["done"]

    state = await band.state()
    assert state["report"] == {
        "rows": 2,
        "no_title": {"count": 1, "rows": [3]},
        "duplicate": {"count": 1, "rows": [4]},
    }
    assert state["products"] == 2
    assert [p["title"] for p in await band.products()] == [TITLE, "Second Piece"]


@pytest.mark.scenario("publishers > Catalogue import > Simple list")
async def test_a_simple_list(env: Env) -> None:
    headings = ["Titel", "Komponist", "Arrangeur"]
    rows = [[TITLE, "Ada Example", "Ben Sample"]]
    work = await env.work()
    band = await Band.create(env)
    assert await band.import_file(csv_file(rows, headings)) == ["done"]
    await band.test_and_activate()
    await band.search_catalogue()
    assert await env.decide(await env.entry(work)) == "accepted"
    [before] = await env.publications()

    await reimport(env, band, rows, headings)

    [after] = await env.publications()
    assert after.id == before.id
    assert await env.links(work) == {TITLE: "linked"}
    assert await env.entries(work) == []


@pytest.mark.scenario("publishers > Catalogue import > Number of a box")
async def test_three_pieces_with_the_number_of_a_box(env: Env) -> None:
    band = await Band.create(env)
    await band.import_file(csv_file([row("One"), row("Two"), row("Three")]))
    assert [p["title"] for p in await band.products()] == ["One", "Two", "Three"]
    assert len({p["key"] for p in await band.products()}) == 3


@pytest.mark.scenario("publishers > Catalogue import > Two arrangements in one box")
async def test_two_arrangements_in_one_box(env: Env) -> None:
    band = await Band.create(env)
    await band.import_file(csv_file([row(), row(arranger="Carl Other")]))
    assert [p["arrangers"] for p in await band.products()] == [["Ben Sample"], ["Carl Other"]]


@pytest.mark.scenario("publishers > Catalogue import > Unsupported file")
async def test_unsupported_files_are_refused(env: Env) -> None:
    band = await Band.create(env)
    for content, name in (
        (b"%PDF-1.7\n", "prices.pdf"),
        (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(64), "old.xls"),
    ):
        refused = await band.upload(content, name, expect=422)
        assert refused == {"detail": "unsupported_file"}
    assert list(env.access.uploads.glob(f"{band.uuid.hex}-*")) == []


@pytest.mark.scenario("publishers > Catalogue import > Too large")
async def test_files_beyond_a_limit(env: Env, monkeypatch) -> None:
    band = await Band.create(env)
    monkeypatch.setattr(spreadsheet, "MAX_BYTES", 100)
    refused = await band.upload(csv_file([row()] * 10), expect=413)
    assert refused == {"detail": {"code": "file_too_large", "limit": 100}}
    monkeypatch.undo()

    monkeypatch.setattr(spreadsheet, "MAX_UNPACKED", 100)
    refused = await band.upload(xlsx_file(("List", [["Titel"], [TITLE]])), expect=422)
    assert refused == {"detail": {"code": "unpacked_too_large", "limit": 100}}
    monkeypatch.undo()

    monkeypatch.setattr(spreadsheet, "MAX_ROWS", 2)
    monkeypatch.setattr(importing, "BATCH", 1)
    upload = (await band.upload(csv_file([row("One"), row("Two"), row("Three")])))["upload"]
    job = await band.start(upload, columns={"title": 0}, heading_row=1)
    assert await env.run(job["job_id"]) == ["too_many_rows"]
    state = await band.state()
    assert (state["code"], state["limit"]) == ("too_many_rows", 100_000)
    assert await band.product_count() == 0


@pytest.mark.scenario("publishers > Catalogue import > Not for editors")
async def test_editors_and_listeners_cannot_upload(env: Env) -> None:
    band = await Band.create(env)
    await create_user(env.client, env.admin, "other", "listener")
    for user in (env.editor, await login(env.client, "other")):
        await band.upload(csv_file([row()]), expect=403, user=user)
    assert list(env.access.uploads.glob(f"{band.uuid.hex}-*")) == []


async def test_what_an_import_refuses(env: Env) -> None:
    band = await Band.create(env)
    upload = (await band.upload(csv_file([row()])))["upload"]

    refused = await band.start(upload, expect=422, columns={"grade": 5}, heading_row=1)
    assert refused["detail"] == {
        "code": "invalid_config",
        "field": "columns",
        "reason": "title_required",
    }
    missing = str(uuid.uuid4())
    for other in (missing, "../../etc/passwd"):
        refused = await band.start(other, expect=404, columns={"title": 0}, heading_row=1)
        assert refused["detail"] == "upload_missing"
    # The upload belongs to its publisher.
    second = await Band.create(env, "Second Archive")
    await second.preview(upload, expect=404)
    queried = await env.publisher()
    response = await env.client.post(
        f"{API}/publishers/{queried.id}/catalogue/files",
        content=b"Titel\r\n",
        headers=env.admin.headers,
    )
    assert response.json() == {"detail": "no_catalogue_adapter"}


@pytest.mark.scenario("publishers > Catalogue import > Import started twice")
async def test_a_second_import_is_refused(env: Env) -> None:
    band = await Band.create(env)
    upload = (await band.upload(csv_file([row()])))["upload"]
    job = await band.start(upload)

    refused = await band.start(upload, expect=409)

    assert refused["detail"] == "import_running"
    assert (await band.state())["job_id"] == job["job_id"]
    assert await env.run(job["job_id"]) == ["done"]
    assert await band.product_count() == 1


class Stop(BaseException):
    """The server stops: not an exception a handler may catch."""


async def one_run(env: Env, job_id: str, report=None, cancelled=None):
    """One run of the import's item, with a hook after each batch."""
    job = await env.job(job_id)
    ctx = context(job.id, json.loads(job.params_json), 0)
    if report is not None:

        async def written(progress: float, message: str | None) -> None:
            await report()

        ctx = ItemContext(
            job.id,
            ctx.item_id,
            0,
            "",
            ctx.params,
            written,
            cancelled or ctx._check_cancelled,
        )
        ctx.report = lambda progress, message=None: written(progress, message)
    return await env.app.state.job_handlers.get(job.type).run_item(ctx)


async def found(env: Env, band: Band, title: str) -> list[str]:
    client = env.access.client(band.uuid, None, 60, adapter_type="catalogue_file")
    return [hit.title for hit in await client.catalogue(Query(title), 5)]


async def old_and_new(env: Env, monkeypatch) -> tuple[Band, str]:
    """A band archive with an imported catalogue and an import of a newer file not yet run."""
    band = await Band.create(env)
    await band.import_file(csv_file([row("Old Piece")]))
    monkeypatch.setattr(importing, "BATCH", 2)
    rows = [row(title) for title in ("One", "Two", "Three", "Four", "Five")]
    upload = (await band.upload(csv_file(rows)))["upload"]
    return band, (await band.start(upload))["job_id"]


@pytest.mark.scenario("publishers > Catalogue import > Server restarted during an import")
async def test_an_import_continues_after_a_restart(env: Env, monkeypatch) -> None:
    band, job_id = await old_and_new(env, monkeypatch)

    async def stop() -> None:
        raise Stop

    with pytest.raises(Stop):
        await one_run(env, job_id, stop)
    assert await found(env, band, "Old Piece") == ["Old Piece"]
    assert await found(env, band, "One") == []
    assert await band.product_count() == 3

    assert (await one_run(env, job_id)).message == "done"
    assert await found(env, band, "One") == ["One"]
    assert await found(env, band, "Old Piece") == []
    assert [p["title"] for p in await band.products()] == ["One", "Two", "Three", "Four", "Five"]

    # A crash after the switch: the run that follows finds it done.
    assert (await one_run(env, job_id)).message == "done"
    assert await band.product_count() == 5


async def test_a_run_that_lost_its_lease_leaves_the_other_one_alone(env: Env, monkeypatch) -> None:
    band, job_id = await old_and_new(env, monkeypatch)
    second = []

    async def take_over() -> None:
        if not second:
            second.append(None)
            second[0] = await one_run(env, job_id)

    result = await one_run(env, job_id, take_over)

    assert (second[0].message, result.message) == ("done", "stopped")
    assert await band.product_count() == 5
    assert (await band.state())["products"] == 5


@pytest.mark.scenario("publishers > Catalogue import > Import fails")
async def test_a_failed_and_a_cancelled_import_keep_the_catalogue(env: Env, monkeypatch) -> None:
    band = await Band.create(env)
    await band.import_file(csv_file([row("Old Piece")]), "old.csv")
    monkeypatch.setattr(importing, "BATCH", 1)

    async def unchanged(code: str) -> None:
        state = await band.state()
        assert (state["code"], state["file_name"], state["job_id"]) == (code, "old.csv", None)
        assert await found(env, band, "Old Piece") == ["Old Piece"]
        assert await band.product_count() == 1

    # No usable row.
    assert await band.import_file(csv_file([row(title="")])) == ["no_products"]
    await unchanged("no_products")
    # Not readable any more.
    upload = (await band.upload(csv_file([row()])))["upload"]
    job = await band.start(upload)
    [path] = [p for p in env.access.uploads.glob(f"{band.uuid.hex}-*") if p.suffix != ".name"]
    path.write_bytes(b"PK\x03\x04 broken")
    assert await env.run(job["job_id"]) == ["unreadable_file"]
    await unchanged("unreadable_file")
    # Gone.
    upload = (await band.upload(csv_file([row()])))["upload"]
    job = await band.start(upload)
    for path in env.access.uploads.glob(f"{band.uuid.hex}-*"):
        if path.suffix != ".name":
            path.unlink()
    assert await env.run(job["job_id"]) == ["upload_missing"]
    await unchanged("upload_missing")
    # Cancelled before it ran.
    upload = (await band.upload(csv_file([row("One"), row("Two")])))["upload"]
    job = await band.start(upload)
    await env.request("POST", f"/jobs/{job['job_id']}/cancel", 200, user=env.admin)
    await unchanged("cancelled")

    # Cancelled while it runs.
    upload = (await band.upload(csv_file([row("One"), row("Two")])))["upload"]
    job = await band.start(upload)
    await env.claim(uuid.UUID(job["job_id"]))
    cancelled = []

    async def cancel() -> None:
        if not cancelled:
            cancelled.append(True)
            await env.request("POST", f"/jobs/{job['job_id']}/cancel", 200, user=env.admin)

    async def is_cancelled() -> bool:
        return bool(cancelled)

    assert (await one_run(env, job["job_id"], cancel, is_cancelled)).message == "stopped"
    await unchanged("cancelled")
    upload_path = env.access.uploads / f"{band.uuid.hex}-{upload}"
    assert not upload_path.exists()


async def test_a_cancellation_that_is_not_noticed_prevents_the_switch(
    env: Env, monkeypatch
) -> None:
    band, job_id = await old_and_new(env, monkeypatch)

    async def cancel() -> None:
        async with env.sessionmaker() as session, session.begin():
            await jobs.stop_job(session, uuid.UUID(job_id))

    assert (await one_run(env, job_id, cancel)).message == "stopped"
    assert await found(env, band, "Old Piece") == ["Old Piece"]
    assert await band.product_count() == 1


@pytest.mark.scenario("publishers > Catalogue import > Publisher deleted during an import")
async def test_the_publisher_is_deleted_during_an_import(env: Env, monkeypatch) -> None:
    band, job_id = await old_and_new(env, monkeypatch)
    deleted = []

    async def delete() -> None:
        if not deleted:
            deleted.append(True)
            await env.request("DELETE", band.path, 204, user=env.admin)

    result = await one_run(env, job_id, delete)

    assert not result.failed
    assert await band.product_count() == 0
    async with env.sessionmaker() as session:
        assert await session.get(PublisherCatalogue, band.uuid) is None
    assert list(env.access.uploads.glob(f"{band.uuid.hex}-*")) == []
    assert (await env.job(job_id)).status.value == "cancelled"


async def test_the_adapter_changes_during_an_import(env: Env, monkeypatch) -> None:
    band, job_id = await old_and_new(env, monkeypatch)

    async def change() -> None:
        await env.request(
            "PATCH",
            band.path,
            200,
            user=env.admin,
            website=env.fake.website,
            adapter_type="structured_data",
            adapter_config={"search_url": f"{env.fake.website}/search?q={{query}}"},
        )

    assert (await one_run(env, job_id, change)).message == "no_catalogue_adapter"
    assert [p["title"] for p in await band.products()] == ["Old Piece"]


async def test_old_uploads_are_deleted(env: Env) -> None:
    band = await Band.create(env)
    running = await Band.create(env, "Second Archive")
    old = (await band.upload(csv_file([row()])))["upload"]
    needed = (await running.upload(csv_file([row()])))["upload"]
    await running.start(needed)
    past = time.time() - 2 * 24 * 3600
    for path in env.access.uploads.glob("*"):
        os.utime(path, (past, past))

    await band.upload(csv_file([row()]))  # cleans up

    await band.preview(old, expect=404)
    await running.preview(needed)


# --- searching the catalogue ------------------------------------------------------------------


@pytest.mark.scenario("publishers > Searching a catalogue > Several products with one title")
async def test_the_named_person_among_many_equal_titles(env: Env) -> None:
    rows = [row(arranger=f"Name Other{i}", number=f"N-{i}") for i in range(220)]
    rows.insert(210, row(number="RIGHT"))
    _band, work = await searched(env, rows, arranger="Ben Sample")

    [entry] = await env.entries(work)
    assert (await publication(env)).order_number == "RIGHT"
    assert proposal(entry)["publication_id"] == str((await publication(env)).id)


@pytest.mark.scenario("publishers > Searching a catalogue > Small difference in the title")
async def test_a_small_difference_in_the_title(env: Env) -> None:
    _band, work = await searched(env, [row("Harbor Lights")], title="The Harbour Lights")
    assert await env.entry(work, "Harbor Lights")


async def test_titles_in_other_scripts(env: Env) -> None:
    band = await Band.create(env)
    titles = ["Вечерний свет", "Утренний мост", "港の光", "山の歌"]
    await band.import_file(csv_file([row(title) for title in titles]))

    assert await found(env, band, "Вечерний свет") == ["Вечерний свет"]
    assert await found(env, band, "港の光") == ["港の光"]


# --- after an import --------------------------------------------------------------------------


@pytest.mark.scenario("publishers > After a catalogue import > Corrected values")
async def test_corrected_values(env: Env) -> None:
    band, work = await searched(env, [row(grade="3")])
    before = await env.entry(work)

    await reimport(env, band, [row(grade="4")])

    [after] = await env.entries(work)
    assert after.id != before.id
    assert proposal(after)["fields"]["grade"] == "4"
    [closed] = await env.entries(work, status="obsolete")
    assert (closed.id, closed.note) == (before.id, "source_changed")


@pytest.mark.scenario("publishers > After a catalogue import > Product gone")
async def test_a_product_that_is_gone(env: Env) -> None:
    band, work = await searched(env, [row()])

    await reimport(env, band, [row("Other Piece")])

    assert await env.entries(work) == []
    assert len(await env.entries(work, status="obsolete")) == 1


@pytest.mark.scenario("publishers > After a catalogue import > Rejected before the import")
async def test_a_rejected_product_stays_rejected(env: Env) -> None:
    band, work = await searched(env, [row()])
    await env.decide(await env.entry(work), "reject")

    await reimport(env, band, [row(grade="4")])

    assert await env.entries(work) == []
    assert await env.links(work) == {TITLE: "rejected"}


@pytest.mark.scenario("publishers > After a catalogue import > Additions of a confirmed product")
async def test_additions_of_a_confirmed_product(env: Env) -> None:
    headings = [*HEADINGS, "ISWC"]
    rows = [[*row(), "T-034.524.680-1"]]
    work = await env.work(iswc="T-034.524.680-1")
    band = await Band.create(env)
    await band.import_file(csv_file(rows, headings))
    await band.test_and_activate()
    await band.search_catalogue()
    assert await env.links(work) == {TITLE: "linked"}
    before = await env.entry(work)
    assert [c["name"] for c in proposal(before)["credits"]] == ["Ben Sample"]

    await reimport(env, band, [[*row(arranger="Carl Sample"), "T-034.524.680-1"]], headings)

    [after] = await env.entries(work)
    assert after.id != before.id
    assert [c["name"] for c in proposal(after)["credits"]] == ["Carl Sample"]


@pytest.mark.scenario("publishers > After a catalogue import > Value removed from the file")
async def test_a_value_removed_from_the_file(env: Env) -> None:
    band, work = await searched(env, [row()])
    await env.decide(await env.entry(work))
    assert (await publication(env)).grade == "3"

    await reimport(env, band, [row(grade="")])

    assert (await publication(env)).grade is None
    assert await env.links(work) == {TITLE: "linked"}


@pytest.mark.scenario("publishers > After a catalogue import > Order numbers assigned later")
async def test_order_numbers_assigned_later(env: Env) -> None:
    work = await env.work()
    band = await Band.create(env)
    without = {"title": 0, "composers": 1, "arrangers": 2}
    await band.import_file(csv_file([row()]), columns=without)
    await band.test_and_activate()
    await band.search_catalogue()
    await env.decide(await env.entry(work))
    before = await publication(env)
    assert before.order_number is None

    await reimport(env, band, [row()], columns={**without, "order_number": 3})
    await band.test_and_activate()
    await band.search_catalogue()

    [after] = await env.publications()
    assert (after.id, after.order_number) == (before.id, "EX-1")
    assert await env.entries(work) == []


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (row(composer="A. Example"), row()),
        (row(number=""), row(number="EX-9")),
    ],
    ids=["a corrected name", "a number added to the file"],
)
async def test_a_changed_row_is_the_same_product(env: Env, before, after) -> None:
    band, work = await searched(env, [before], composer=None)
    await env.decide(await env.entry(work))
    first = await publication(env)

    await reimport(env, band, [after])

    [second] = await env.publications()
    assert second.id == first.id
    assert second.product_key != first.product_key


async def test_two_rows_with_one_number_stay_apart(env: Env) -> None:
    rows = [row(), row(arranger="Carl Other")]
    band, work = await searched(env, rows)
    assert len(await env.publications()) == 2
    assert len(await env.entries(work)) == 2
    ids = {p.id for p in await env.publications()}

    await reimport(env, band, rows)

    assert {p.id for p in await env.publications()} == ids


@pytest.mark.scenario("publishers > After a catalogue import > Original with an edition")
async def test_an_original_with_an_edition_is_searched_once(env: Env) -> None:
    original = row(arranger="", instrumentation="Brass")
    work = await env.work(type="original")
    band = await Band.create(env)
    await band.import_file(csv_file([original]))
    await band.test_and_activate()
    assert await band.search_catalogue() is None  # a plain original is not searched
    await env.search(work)
    await env.decide(await env.entry(work))
    env.clock.advance(3600)
    changed = row(arranger="", instrumentation="Fanfare")

    assert await band.import_file(csv_file([changed])) == ["done"]
    assert await band.search_catalogue() == ["searched"]

    assert (await publication(env)).instrumentation == "Fanfare"
    assert (await env.searches(work))[band.uuid].repeat is False
    env.clock.advance(100 * 24 * 3600)
    assert await env.daily() == {}


@pytest.mark.scenario("publishers > After a catalogue import > Import during a search")
async def test_an_import_during_a_search(env: Env, monkeypatch) -> None:
    work = await env.work()
    band = await active_band(env, [row(grade="1")])
    original = env.access.client
    imported = []

    def client(*args, **kwargs):
        built = original(*args, **kwargs)
        read = built.catalogue

        async def catalogue(query, limit):
            hits = await read(query, limit)
            if not imported:
                imported.append(True)
                # A newer file is imported while these results of the old one are in hand.
                assert await band.import_file(csv_file([row(grade="2")])) == ["done"]
            return hits

        built.catalogue = catalogue
        return built

    monkeypatch.setattr(env.access, "client", client)
    first = (await band.publisher()).catalogue_job_id
    await env.claim(first)
    await env.step(first, 0)

    assert await env.entries(work) == []
    assert await env.publications() == []
    search = (await env.searches(work))[band.uuid]
    assert search.next_at == env.clock()
    await band.search_catalogue()
    [entry] = await env.entries(work)
    assert proposal(entry)["fields"]["grade"] == "2"


@pytest.mark.scenario("publishers > Catalogue import > Newer file")
async def test_a_product_missing_in_a_newer_file(env: Env) -> None:
    band, work = await searched(env, [row()])
    await env.decide(await env.entry(work))

    await reimport(env, band, [row("Other Piece")])

    assert await found(env, band, TITLE) == []
    assert await env.links(work) == {TITLE: "linked"}


@pytest.mark.scenario("publishers > Automatic publisher search > New catalogue")
async def test_a_newer_file_is_searched_for_every_arrangement(env: Env) -> None:
    works = [await env.work(f"Piece {number:03}") for number in range(300)]
    rows = [row(f"Piece {number:03}", number=f"P-{number}") for number in range(300)]
    band = await active_band(env, rows)
    first = (await band.publisher()).catalogue_job_id
    assert len(await env.items(first)) == 6
    await band.search_catalogue()
    env.clock.advance(24 * 3600)

    assert await band.import_file(csv_file(rows)) == ["done"]
    now = env.clock()
    assert await band.search_catalogue() == ["searched"] * 6

    async with env.sessionmaker() as session:
        searches = list(await session.scalars(select(PublisherSearch)))
    assert sorted(s.work_id for s in searches) == sorted(works)
    assert all(s.searched_at == now for s in searches)


async def test_an_earlier_search_is_stopped_and_an_inactive_publisher_waits(env: Env) -> None:
    await env.work()
    band = await active_band(env, [row()])
    first = (await band.publisher()).catalogue_job_id
    await env.request("POST", f"/jobs/{first}/pause", 200, user=env.admin)

    await band.import_file(csv_file([row(grade="4")]))

    second = (await band.publisher()).catalogue_job_id
    assert second != first
    assert (await env.job(first)).status.value == "cancelled"

    await env.claim(uuid.UUID(str(second)))  # running
    await band.import_file(csv_file([row(grade="5")]))
    third = (await band.publisher()).catalogue_job_id
    assert third != second
    assert (await env.job(second)).status.value == "cancelled"
    second = third

    await env.request("POST", f"{band.path}/deactivate", 200, user=env.admin)
    assert await env.run(second) == ["deactivated"]
    await band.import_file(csv_file([row()]))
    assert (await band.publisher()).catalogue_job_id == second


async def test_the_daily_run_searches_a_catalogue_without_a_limit(env: Env, monkeypatch) -> None:
    from anthology.publishers import searching

    monkeypatch.setattr(searching, "DUE_LIMIT", 1)
    await env.work()
    await env.work("Second Piece")
    band = await active_band(env, [row(), row("Second Piece", number="2")])
    await band.search_catalogue()
    env.clock.advance(91 * 24 * 3600)
    scheduler = env.app.state.scheduler
    await scheduler.run_once()
    env.clock.advance(24 * 3600)
    await scheduler.run_once()

    job_id = (await band.publisher()).catalogue_job_id
    assert (await env.job(job_id)).type == "publisher_file_search"
    now = env.clock()
    assert await env.run(job_id) == ["searched"]
    async with env.sessionmaker() as session:
        searched_at = list(await session.scalars(select(PublisherSearch.searched_at)))
    assert searched_at == [now, now]


async def test_a_publisher_registered_again_takes_over_its_editions(env: Env) -> None:
    band, work = await searched(env, [row()])
    await env.decide(await env.entry(work))
    before = await publication(env)
    await env.request("DELETE", band.path, 204, user=env.admin)

    again = await active_band(env, [row()])
    await again.search_catalogue()
    await env.search(work)

    [after] = await env.publications()
    assert (after.id, after.publisher_id) == (before.id, again.uuid)


async def test_a_publisher_that_changes_from_its_website_to_a_file(env: Env) -> None:
    publisher = await env.publisher()
    work = await env.work()
    await env.search(work)
    await env.decide(await env.entry(work))
    before = await publication(env)
    assert before.link

    await env.request(
        "PATCH",
        f"/publishers/{publisher.id}",
        200,
        user=env.admin,
        adapter_type="catalogue_file",
        adapter_config={},
    )
    band = Band(env, str(publisher.id))
    await band.import_file(csv_file([row(number=before.order_number)]))
    await band.test_and_activate()
    env.clock.advance(60)
    await env.search(work)

    [after] = await env.publications()
    assert (after.id, after.link) == (before.id, None)
    assert await env.entries(work) == []


# --- closing and the lock order ---------------------------------------------------------------


async def test_closed_suggestions_are_recorded_one_by_one(env: Env) -> None:
    works = [await env.work() for _ in range(3)]
    band = await active_band(env, [row()])
    await band.search_catalogue()
    entries = {e.id for e in await env.entries()}
    await env.decide(await env.entry(works[0]), "defer")
    async with env.sessionmaker() as session:
        counted = {(c.status, c.confidence): c.value for c in await review.counts(session)}
        seen = max(await session.scalars(select(ChangeLog.id)))

    async with env.sessionmaker() as session, session.begin():
        closed = await review.close_source(
            session, ReviewType.WORK_ASSIGNMENT, band.uuid.hex, "source_changed"
        )

    assert closed == 3
    async with env.sessionmaker() as session:
        audits = list(
            await session.scalars(select(AuditLog).where(AuditLog.action == "review_obsolete"))
        )
        changes = list(
            await session.scalars(
                select(ChangeLog).where(ChangeLog.id > seen, ChangeLog.entity_type == "review_item")
            )
        )
        after = {(c.status, c.confidence): c.value for c in await review.counts(session)}
    assert {a.entity_id for a in audits} == {c.entity_id for c in changes} == entries
    assert {(a.entity_type, a.user_id) for a in audits} == {("review_item", None)}
    assert sorted(json.loads(a.diff_json)["status"][0] for a in audits) == [
        "deferred",
        "open",
        "open",
    ]
    assert {json.loads(a.diff_json)["note"] for a in audits} == {"source_changed"}
    assert sum(counted.values()) == sum(after.values()) == 3
    assert [status.value for status, _ in after] == ["obsolete"]


async def test_imports_a_deletion_and_a_decision_at_the_same_time(env: Env) -> None:
    if env.sessionmaker.kw["bind"].dialect.name != "postgresql":
        pytest.skip("row locks and concurrent writers are tested on PostgreSQL")
    works = [await env.work(f"Piece {n}") for n in range(30)]
    rows = [row(f"Piece {n}", number=str(n)) for n in range(30)]
    bands = []
    for name in ("One", "Two", "Three"):
        band = await Band.create(env, name)
        await band.import_file(csv_file(rows))
        await band.test_and_activate("Piece 0")
        await band.search_catalogue()
        bands.append(band)
    first, second, third = bands

    started = []
    for band in (first, second):
        upload = (await band.upload(csv_file(rows)))["upload"]
        job = (await band.start(upload))["job_id"]
        await env.claim(uuid.UUID(job))
        started.append(job)
    entry = (await env.entries(works[0]))[0]

    results = await asyncio.gather(
        one_run(env, started[0]),
        one_run(env, started[1]),
        env.client.delete(f"{API}{third.path}", headers=env.admin.headers),
        env.client.post(
            f"{API}/review/decisions",
            json={"ids": [str(entry.id)], "decision": "accept"},
            headers=env.editor.headers,
        ),
    )

    assert [results[0].message, results[1].message] == ["done", "done"]
    assert results[2].status_code == 204
    # The import of the entry's publisher closes it; the decision comes before or after that.
    [decided] = [e for e in await env.entries(works[0], status=None) if e.id == entry.id]
    assert (results[3].status_code, decided.status.value, decided.note) in [
        (200, "accepted", None),
        (409, "obsolete", "source_changed"),
    ]


def test_similarity_pads_every_word_like_pg_trgm() -> None:
    assert similarity("cat", "cat") == 1.0
    # pg_trgm: the order of the words does not matter.
    assert similarity("harbor lights", "lights harbor") == 1.0
    assert similarity("", "cat") == 0.0


# --- another website --------------------------------------------------------------------------

LINKED_HEADINGS = [*HEADINGS, "Link"]
NEW_WEBSITE = "https://moved.example"


async def shown_links(env: Env, band: Band) -> list[str]:
    """Every product link the server still shows: editions, undecided suggestions and the
    last test search."""
    links = [p.link for p in await env.publications()]
    for status in ("open", "deferred"):
        for entry in await env.entries(status=status):
            links.append(json.loads(entry.evidence_json).get("link"))
    test = (await env.request("GET", f"{band.path}/test", 200, user=env.admin)).json()
    links += [hit["link"] for hit in test["hits"]]
    return [link for link in links if link]


@pytest.mark.parametrize("website", [NEW_WEBSITE, None], ids=["another", "removed"])
async def test_no_old_link_is_shown_after_another_website(env: Env, website) -> None:
    arranged = await env.work()
    linked = await env.work("Second Piece")
    original = await env.work("Plain Piece", type="original")
    old = env.fake.website
    rows = [
        [*row(), f"{old}/p/1"],
        [*row("Second Piece", number="EX-2"), f"{old}/p/2"],
        [*row("Plain Piece", arranger="", number="EX-3"), f"{old}/p/3"],
    ]
    band = await Band.create(env, website=old)
    assert await band.import_file(csv_file(rows, LINKED_HEADINGS)) == ["done"]
    await band.test_and_activate()
    await band.search_catalogue()
    await env.search(original)
    await env.decide(await env.entry(linked, "Second Piece"))
    await env.decide(await env.entry(arranged), "defer")
    assert await env.entries(original)
    assert len(await shown_links(env, band)) > 3

    await env.request("PATCH", band.path, 200, user=env.admin, website=website)

    assert await shown_links(env, band) == []
    for work in (arranged, original):
        assert await env.entries(work) == []
        [closed] = await env.entries(work, status="obsolete")
        assert closed.note == "source_changed"
        assert (await env.searches(work))[band.uuid].repeat

    # The plain original is searched again after the activation.
    await band.test_and_activate()
    await band.search_catalogue()
    for work, title in ((arranged, TITLE), (original, "Plain Piece")):
        assert await env.entry(work, title)
    assert (await env.searches(original))[band.uuid].repeat is False
    assert await env.links(linked) == {"Second Piece": "linked"}
    assert await shown_links(env, band) == []


async def test_a_test_search_that_ends_after_another_website_shows_no_old_link(
    env: Env, monkeypatch
) -> None:
    old = env.fake.website
    band = await Band.create(env, website=old)
    await band.import_file(csv_file([[*row(), f"{old}/p/1"]], LINKED_HEADINGS))
    original = env.access.client

    def client(*args, **kwargs):
        built = original(*args, **kwargs)
        read = built.catalogue

        async def catalogue(query, limit):
            hits = await read(query, limit)
            await env.request("PATCH", band.path, 200, user=env.admin, website=NEW_WEBSITE)
            return hits

        built.catalogue = catalogue
        return built

    monkeypatch.setattr(env.access, "client", client)

    result = await band.test_search()

    assert result["hits"] and [hit["link"] for hit in result["hits"]] == [None]
