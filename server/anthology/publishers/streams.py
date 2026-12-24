"""The stream ``publishers.list`` (admins; docs/architecture/sync-protocol.md): every publisher
with its status and the state of its last test search, by name."""

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from anthology.db.types import utcnow
from anthology.publishers import service
from anthology.publishers.adapters.base import PublisherAdapter
from anthology.publishers.models import Publisher, PublisherTest, TestState
from anthology.publishers.schemas import PublisherRow
from anthology.sync.feed import ChangeEvent
from anthology.sync.streams import (
    KeyQuery,
    Meta,
    Row,
    RowChange,
    SortKey,
    StreamContext,
    StreamError,
)
from anthology.users.models import Role
from anthology.users.service import SessionInfo

KEY = (Publisher.sort_name, Publisher.id)


class PublishersStream:
    name = "publishers.list"
    entity_types = frozenset({service.ENTITY})

    def __init__(self, adapters: dict[str, PublisherAdapter]) -> None:
        self._adapters = adapters

    def allowed(self, session: SessionInfo) -> bool:
        return session.role == Role.ADMIN

    def validate(self, params: dict[str, Any]) -> dict[str, Any]:
        if params:
            raise StreamError("invalid_params", "this stream takes no parameters")
        return {}

    async def meta(self, db: AsyncSession, ctx: StreamContext) -> Meta:
        total = await db.scalar(select(func.count()).select_from(Publisher)) or 0
        active = await db.scalar(
            select(func.count()).where(
                Publisher.active.is_(True), Publisher.adapter_type.in_(list(self._adapters))
            )
        )
        return Meta(total=total, counters={"active": active or 0})

    def key_query(self, ctx: StreamContext) -> KeyQuery:
        return KeyQuery(query=select(Publisher), columns=KEY)

    async def rows(
        self, db: AsyncSession, ctx: StreamContext, after: SortKey | None, limit: int
    ) -> list[Row]:
        key_query = self.key_query(ctx)
        query = key_query.query
        if after is not None:
            # Keys travel as JSON: the ID back to a UUID.
            query = query.where(key_query.after((after[0], uuid.UUID(str(after[1])))))
        publishers = list(
            await db.scalars(
                query.order_by(*key_query.ordering())
                .limit(limit)
                .execution_options(populate_existing=True)
            )
        )
        tests = {
            test.publisher_id: test
            for test in await db.scalars(
                select(PublisherTest)
                .where(PublisherTest.publisher_id.in_([p.id for p in publishers]))
                .execution_options(populate_existing=True)
            )
        }
        return [self._row(publisher, tests.get(publisher.id)) for publisher in publishers]

    async def changes(
        self, db: AsyncSession, ctx: StreamContext, event: ChangeEvent
    ) -> list[RowChange]:
        publisher = await db.get(Publisher, event.entity_id, populate_existing=True)
        if publisher is None:
            return [RowChange(op="remove", id=str(event.entity_id))]
        test = await db.get(PublisherTest, publisher.id, populate_existing=True)
        row = self._row(publisher, test)
        return [RowChange(op="upsert", id=row.id, key=row.key, row=row)]

    def _row(self, publisher: Publisher, test: PublisherTest | None) -> Row:
        state, code = (test.state, test.code) if test else (None, None)
        if test is not None and service.overdue(test, utcnow()):
            state, code = TestState.FAILED, "timeout"  # written when the test is read
        key = (publisher.sort_name, str(publisher.id))
        model = PublisherRow(
            id=str(publisher.id),
            key=list(key),
            name=publisher.name,
            country=publisher.country,
            website=publisher.website,
            adapter_type=publisher.adapter_type,
            status=service.status_of(publisher, self._adapters),
            rate_limit_per_min=publisher.rate_limit_per_min,
            last_queried_at=publisher.last_queried_at,
            test_state=state,
            test_code=code,
        )
        return Row(id=model.id, key=key, data=model.model_dump(mode="json", exclude={"id", "key"}))
