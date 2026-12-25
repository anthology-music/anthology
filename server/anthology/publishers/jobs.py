"""The publisher jobs: ``publisher_test`` (one test search, spec: publishers, Test search),
``publisher_search`` and ``publisher_catalogue`` (works searched by hand and daily),
``publisher_catalogue_import`` (``importing``) and ``publisher_file_search`` (all works
concerned in a publisher's catalogue file).

While a request slot is busy the item waits without holding a job slot and starts again from
the beginning; what was requested since the start of the test is read from the store. Job
titles and messages never contain the search term, an address or a hit: every signed-in user
sees jobs.
"""

import dataclasses
import json
import logging
import uuid
from collections.abc import Callable
from datetime import datetime, time, timedelta

from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from anthology.jobs import service as jobs
from anthology.jobs.handlers import ItemContext, ItemResult
from anthology.jobs.models import Job, ScheduleFrequency
from anthology.jobs.schedules import ScheduleConfig, ScheduleSpec
from anthology.publishers import editions, importing, searching, service
from anthology.publishers.adapters.base import Hit, Query
from anthology.publishers.adapters.language_model import fits
from anthology.publishers.client import PublisherClient, cleanup, mask_url, term_parameters
from anthology.publishers.errors import Overloaded, PublisherError, PublisherGone, Wait
from anthology.publishers.models import (
    Publisher,
    PublisherSearch,
    PublisherTest,
    SearchOutcome,
    TestState,
)

logger = logging.getLogger(__name__)

# A test search reads at most this many product pages.
TEST_HITS = 3


def merged(seen: list[dict], lines: list[dict]) -> list[dict]:
    """The requests of a test search over its restarts: every address once; each "too many
    requests" answer was a request of its own."""
    result = list(seen)
    keys = {line["key"] for line in result if not line["retry"]}
    for line in lines:
        if line["retry"]:
            result.append(line)
        elif line["key"] not in keys:
            keys.add(line["key"])
            result.append(line)
    return result


class PublisherTestHandler:
    type = service.JOB_TYPE
    parallel_items = 1

    def __init__(self) -> None:
        self._access: service.PublisherAccess | None = None

    def bind(self, access: service.PublisherAccess) -> None:
        self._access = access

    async def run_item(self, ctx: ItemContext) -> ItemResult:
        publisher_id = uuid.UUID(ctx.params["publisher_id"])
        try:
            return await self._run(ctx, publisher_id)
        except PublisherGone:
            await self._access.forget(publisher_id)
            return ItemResult(message="deleted")
        except Exception as error:
            # Neither the message nor the log: the text of an error may contain an address.
            logger.warning("test search failed: %s", type(error).__name__)
            try:
                return await self._finish(ctx, publisher_id, TestState.FAILED, "error")
            except Exception as again:
                logger.warning("test search not stored: %s", type(again).__name__)
                return ItemResult(message="error", failed=True)

    async def _run(self, ctx: ItemContext, publisher_id: uuid.UUID) -> ItemResult:
        access = self._access
        async with access.sessionmaker() as session:
            publisher = await session.get(Publisher, publisher_id)
            test = await session.get(PublisherTest, publisher_id)
        if publisher is None:
            await access.forget(publisher_id)
            return ItemResult(message="deleted")
        if test is None or test.job_id != ctx.job_id or test.state != TestState.RUNNING:
            return ItemResult(message="superseded")
        deadline = test.started_at + service.TEST_LIMIT
        if access.clock() > deadline:
            return await self._finish(ctx, publisher_id, TestState.FAILED, "timeout")
        adapter = access.adapters.get(test.adapter_type)
        if adapter is None:
            return await self._finish(ctx, publisher_id, TestState.FAILED, "adapter_unavailable")

        config = json.loads(test.adapter_config_json)
        query = Query(test.query_title, test.query_person)
        template = str(config.get("search_url", ""))
        client: PublisherClient

        async def progress() -> None:
            await ctx.report(min(len(client.lines) / (TEST_HITS + 2), 0.9))

        client = access.client(
            publisher_id,
            test.website,
            publisher.rate_limit_per_min,
            adapter_type=test.adapter_type,
            fresh_since=test.started_at,
            mask=lambda url: mask_url(url, query.term, term_parameters(template)),
            on_request=progress,
        )
        model_read = access.uses_model(test.adapter_type)
        try:
            hits = await adapter.search(client, config, query, TEST_HITS)
        except (Wait, Overloaded) as pause:
            asked = isinstance(pause, Overloaded) or pause.asked
            if access.clock() + timedelta(seconds=pause.seconds) > deadline:
                code = "overloaded" if asked else "too_slow"
                return await self._finish(ctx, publisher_id, TestState.FAILED, code, client=client)
            await self._save(ctx, publisher_id, client)
            return ItemResult(wait_seconds=pause.seconds, message="waiting")
        except PublisherError as error:
            return await self._finish(
                ctx,
                publisher_id,
                TestState.FAILED,
                error.code,
                detail=error.detail,
                client=client,
            )
        client.mark(hits)
        code = None
        if not model_read:
            state = TestState.OK if any(hit.title for hit in hits) else TestState.NOTHING_FOUND
        elif any(hit.title and hit.complete for hit in hits):
            # Without a product the model read, the test would say nothing about it.
            state = TestState.OK
        elif client.unread:
            state, code = TestState.FAILED, client.unread
        else:
            state = TestState.NOTHING_FOUND
            if hits and not any(hit.title and fits(query.title, hit.title) for hit in hits):
                code = "no_similar_title"
        return await self._finish(ctx, publisher_id, state, code, hits=hits, client=client)

    async def _drop_old_links(
        self, session: AsyncSession, publisher_id: uuid.UUID, hits: list[Hit]
    ) -> None:
        """The website may have changed while a catalogue was read: its links are only
        shown if they lead to the current one. The publisher stays locked until the result
        is stored, so that no change slips in between."""
        if not any(hit.link for hit in hits):
            return
        current = (
            await session.execute(
                select(Publisher.website, Publisher.adapter_type)
                .where(Publisher.id == publisher_id)
                .with_for_update()
            )
        ).first()
        if current is None or not self._access.reads_catalogue(current.adapter_type):
            return
        leads = editions.leads_to(current.website)
        for hit in hits:
            if hit.link and not leads(hit.link):
                hit.link = None

    async def _requests(
        self,
        session: AsyncSession,
        publisher_id: uuid.UUID,
        client: PublisherClient | None,
    ) -> str:
        seen = await session.scalar(
            select(PublisherTest.requests_json).where(PublisherTest.publisher_id == publisher_id)
        )
        return json.dumps(merged(json.loads(seen or "[]"), client.lines if client else []))

    def _own(self, ctx: ItemContext, publisher_id: uuid.UUID):
        """Results are written only while the test is running and belongs to this job, so
        that nothing overwrites a cancelled one."""
        return update(PublisherTest).where(
            PublisherTest.publisher_id == publisher_id,
            PublisherTest.job_id == ctx.job_id,
            PublisherTest.state == TestState.RUNNING,
        )

    async def _save(
        self, ctx: ItemContext, publisher_id: uuid.UUID, client: PublisherClient
    ) -> None:
        async with self._access.sessionmaker() as session, session.begin():
            requests = await self._requests(session, publisher_id, client)
            await session.execute(self._own(ctx, publisher_id).values(requests_json=requests))

    async def _finish(
        self,
        ctx: ItemContext,
        publisher_id: uuid.UUID,
        state: TestState,
        code: str | None,
        *,
        detail: str | None = None,
        hits: list[Hit] | None = None,
        client: PublisherClient | None = None,
    ) -> ItemResult:
        access = self._access
        async with access.sessionmaker() as session, session.begin():
            await self._drop_old_links(session, publisher_id, hits or [])
            requests = await self._requests(session, publisher_id, client)
            result = await session.execute(
                self._own(ctx, publisher_id).values(
                    state=state,
                    code=code,
                    detail=detail[:255] if detail else None,
                    hits_json=json.dumps([dataclasses.asdict(hit) for hit in hits or []]),
                    requests_json=requests,
                )
            )
            if result.rowcount:
                if json.loads(requests):
                    await session.execute(
                        update(Publisher)
                        .where(Publisher.id == publisher_id)
                        .values(last_queried_at=access.clock())
                    )
                await service.changed(session, publisher_id)
        try:
            await cleanup(access.sessionmaker, access.clock())
        except Exception as error:  # the result is stored; the next job cleans up
            logger.warning("clean-up of publisher pages failed: %s", type(error).__name__)
        return ItemResult(message=code or state.value, failed=state == TestState.FAILED)


async def _cancelled(session: AsyncSession, job: Job) -> None:
    """A cancelled job leaves its test search as failed."""
    publisher_id = await session.scalar(
        select(PublisherTest.publisher_id).where(
            PublisherTest.job_id == job.id, PublisherTest.state == TestState.RUNNING
        )
    )
    if publisher_id is None:
        return
    await session.execute(
        update(PublisherTest)
        .where(PublisherTest.publisher_id == publisher_id)
        .values(state=TestState.FAILED, code="cancelled")
    )
    await service.changed(session, publisher_id)


jobs.on_cancelled(service.JOB_TYPE, _cancelled)


# --- searching works (spec: publishers, Searching a work at publishers) ---------------------

# A publisher gets at most this long in a manual search.
SEARCH_LIMIT = timedelta(minutes=10)
# A pause the publisher asks for that goes beyond this ends an item of the daily search.
PAUSE_LIMIT = timedelta(hours=1)
# The daily search stops asking a publisher after this many of its failures in a row.
FAILURES = 3


class _WorkSearch:
    """What the items of the manual and the daily search share."""

    def __init__(self) -> None:
        self._access: service.PublisherAccess | None = None

    def bind(self, access: service.PublisherAccess) -> None:
        self._access = access

    async def _search(
        self,
        publisher_id: uuid.UUID,
        config_version: int,
        work_id: uuid.UUID,
        *,
        manual: bool,
        clean: bool = True,
    ) -> ItemResult:
        access = self._access
        try:
            started = await searching.started_at(access, publisher_id, work_id)
            limit = started + (SEARCH_LIMIT if manual else PAUSE_LIMIT)
            if manual and access.clock() > limit:
                outcome = searching.Outcome(SearchOutcome.FAILED, "too_slow")
            else:
                try:
                    outcome = await searching.search_work(
                        access, publisher_id, config_version, work_id, manual=manual
                    )
                except (Wait, Overloaded) as pause:
                    asked = isinstance(pause, Overloaded) or pause.asked
                    beyond = access.clock() + timedelta(seconds=pause.seconds) > limit
                    # The daily search waits for its own rate limit as long as it takes.
                    if not (beyond and (manual or asked)):
                        return ItemResult(wait_seconds=pause.seconds, message="waiting")
                    code = "overloaded" if asked else "too_slow"
                    outcome = searching.Outcome(SearchOutcome.FAILED, code)
            # The daily run ends at the limit; earlier outcomes stay.
            if outcome.code == "model_limit" and not manual:
                return ItemResult(message="model_limit")
            await searching.record(access, publisher_id, config_version, work_id, outcome)
        except searching.Stopped as stop:
            if stop.reason == "deleted":
                await access.forget(publisher_id)
            return ItemResult(message=stop.reason)
        if clean:
            try:
                await cleanup(access.sessionmaker, access.clock())
            except Exception as error:  # the outcome is stored; the next job cleans up
                logger.warning("clean-up of publisher pages failed: %s", type(error).__name__)
        return ItemResult(
            message=outcome.code or outcome.outcome.value,
            failed=outcome.outcome == SearchOutcome.FAILED,
        )


class PublisherSearchHandler(_WorkSearch):
    """A manual search: one item per publisher, side by side."""

    type = searching.SEARCH_JOB
    parallel_items = 4

    async def run_item(self, ctx: ItemContext) -> ItemResult:
        publisher_id, config_version = ctx.params["publishers"][ctx.position]
        return await self._search(
            uuid.UUID(publisher_id),
            config_version,
            uuid.UUID(ctx.params["work_id"]),
            manual=True,
        )


class PublisherCatalogueHandler(_WorkSearch):
    """The daily search of one publisher: one item per due work."""

    type = searching.CATALOGUE_JOB
    parallel_items = 1

    async def run_item(self, ctx: ItemContext) -> ItemResult:
        publisher_id = uuid.UUID(ctx.params["publisher_id"])
        work_ids = [uuid.UUID(value) for value in ctx.params["work_ids"]]
        work_id = work_ids[ctx.position]
        started = datetime.fromisoformat(ctx.params["started"])
        async with self._access.sessionmaker() as session:
            previous = work_ids[: ctx.position]
            broken = await searching.failures_in_a_row(session, publisher_id, previous, started)
            row = await session.get(PublisherSearch, (publisher_id, work_id))
        if broken >= FAILURES or (
            row is not None and row.searched_at is not None and row.searched_at >= started
        ):
            return ItemResult(message="skipped")
        if (row is None or row.started_at is None) and await self._limit_reached(publisher_id):
            return ItemResult(message="skipped")
        result = await self._search(
            publisher_id, ctx.params["config_version"], work_id, manual=False
        )
        if result.message == "work_deleted":
            return ItemResult(message="skipped")
        return result

    async def _limit_reached(self, publisher_id: uuid.UUID) -> bool:
        """Whether this publisher needs the language model and the automatic search has used
        its part of the day's requests."""
        access = self._access
        async with access.sessionmaker() as session:
            adapter_type = await session.scalar(
                select(Publisher.adapter_type).where(Publisher.id == publisher_id)
            )
        if not access.uses_model(adapter_type) or access.language_model is None:
            return False
        return await access.language_model.usage.reached(searching.AUTOMATIC_SHARE)


class PublisherFileSearchHandler(_WorkSearch):
    """The search of a whole catalogue file: each item takes the next due works, so that the
    job carries no list of them."""

    type = searching.FILE_SEARCH_JOB
    parallel_items = 1

    async def run_item(self, ctx: ItemContext) -> ItemResult:
        access = self._access
        publisher_id = uuid.UUID(ctx.params["publisher_id"])
        config_version = ctx.params["config_version"]
        async with access.sessionmaker() as session:
            publisher = await session.get(Publisher, publisher_id)
            if publisher is None:
                return ItemResult(message="deleted")
            if not publisher.active:
                return ItemResult(message="deactivated")
            if publisher.config_version != config_version:
                return ItemResult(message="changed")
            if not access.reads_catalogue(publisher.adapter_type):
                return ItemResult(message="adapter_unavailable")
            due = await searching.due_works(
                session, publisher, access.clock(), searching.FILE_BATCH
            )
        failed = False
        for index, work_id in enumerate(due):
            if await ctx.cancelled():
                break
            result = await self._search(
                publisher_id, config_version, work_id, manual=False, clean=False
            )
            # The publisher changed: nothing is recorded any more.
            if result.message in ("deleted", "deactivated", "changed", "adapter_unavailable"):
                return result
            failed = failed or result.failed
            await ctx.report((index + 1) / len(due))
        return ItemResult(message="searched", failed=failed)


class CatalogueImportHandler:
    type = importing.IMPORT_JOB
    parallel_items = 1

    def __init__(self) -> None:
        self._access: service.PublisherAccess | None = None

    def bind(self, access: service.PublisherAccess) -> None:
        self._access = access

    async def run_item(self, ctx: ItemContext) -> ItemResult:
        return await importing.run(self._access, ctx)


jobs.on_cancelled(importing.IMPORT_JOB, importing.cancelled)


async def _search_cancelled(session: AsyncSession, job: Job) -> None:
    """Its outcomes stay as they were; open lists learn that nothing runs any more."""
    work_ids = await session.scalars(
        select(PublisherSearch.work_id).where(PublisherSearch.job_id == job.id).distinct()
    )
    await searching.search_changed(session, list(work_ids))


jobs.on_cancelled(searching.SEARCH_JOB, _search_cancelled)


class CatalogueOptions(BaseModel):
    pass


def schedule(access: Callable[[], service.PublisherAccess]) -> ScheduleSpec:
    """The daily search, with the app's publisher access."""

    async def start(
        session: AsyncSession, options: BaseModel, created_by: uuid.UUID
    ) -> uuid.UUID | None:
        await importing.cleanup_uploads(access())
        return await searching.start_catalogue(session, access(), created_by)

    return ScheduleSpec(
        type=searching.SCHEDULE_TYPE,
        default=ScheduleConfig(
            enabled=True, frequency=ScheduleFrequency.DAILY, time_of_day=time(5)
        ),
        options=CatalogueOptions,
        start=start,
    )
