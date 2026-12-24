"""The job ``publisher_test``: one test search (spec: publishers, Test search).

While a request slot is busy the item waits without holding a job slot and starts again from
the beginning; what was requested since the start of the test is read from the store. Job
titles and messages never contain the search term, an address or a hit: every signed-in user
sees jobs.
"""

import dataclasses
import json
import logging
import uuid
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from anthology.jobs import service as jobs
from anthology.jobs.handlers import ItemContext, ItemResult
from anthology.jobs.models import Job
from anthology.publishers import service
from anthology.publishers.adapters.base import Hit, Query
from anthology.publishers.client import PublisherClient, cleanup, mask_url, term_parameters
from anthology.publishers.errors import Overloaded, PublisherError, PublisherGone, Wait
from anthology.publishers.models import Publisher, PublisherTest, TestState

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
            fresh_since=test.started_at,
            mask=lambda url: mask_url(url, query.term, term_parameters(template)),
            on_request=progress,
        )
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
        found = any(hit.title for hit in hits)
        state = TestState.OK if found else TestState.NOTHING_FOUND
        return await self._finish(ctx, publisher_id, state, None, hits=hits, client=client)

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
