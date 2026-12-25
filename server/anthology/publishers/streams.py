"""The publisher streams (docs/architecture/sync-protocol.md): ``publishers.list`` (admins:
every publisher with its status and the state of its last test search, by name),
``publishers.editions`` (the editions of a work) and ``publishers.searches`` (editors and
admins: the searches of a work at the active publishers)."""

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from anthology.db.types import utcnow
from anthology.jobs import service as jobs
from anthology.publishers import editions, searching, service
from anthology.publishers.adapters.base import PublisherAdapter
from anthology.publishers.models import (
    LinkState,
    Publication,
    PublicationWork,
    Publisher,
    PublisherSearch,
    PublisherTest,
    TestState,
)
from anthology.publishers.schemas import PublisherRow, PublisherSearchRow, WorkEditionRow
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
            profile_ref=publisher.profile_ref,
        )
        return Row(id=model.id, key=key, data=model.model_dump(mode="json", exclude={"id", "key"}))


def _work_id(params: dict[str, Any]) -> dict[str, Any]:
    if set(params) != {"work_id"}:
        raise StreamError("invalid_params", "work_id is required")
    try:
        return {"work_id": uuid.UUID(str(params["work_id"]))}
    except ValueError as error:
        raise StreamError("invalid_params", "work_id is not an ID") from error


def _upsert(row: Row) -> RowChange:
    return RowChange(op="upsert", id=row.id, key=row.key, row=row)


def _model_row(model, key: tuple) -> Row:
    return Row(id=model.id, key=key, data=model.model_dump(mode="json", exclude={"id", "key"}))


EDITION_KEY = (Publication.publisher_name, Publication.title, Publication.id)


class EditionsStream:
    """The editions of one work, by publisher and title."""

    name = "publishers.editions"
    entity_types = frozenset({editions.EDITION})

    def allowed(self, session: SessionInfo) -> bool:
        return True

    def validate(self, params: dict[str, Any]) -> dict[str, Any]:
        return _work_id(params)

    def key_query(self, ctx: StreamContext) -> KeyQuery:
        query = (
            select(Publication)
            .join(PublicationWork, PublicationWork.publication_id == Publication.id)
            .where(
                PublicationWork.work_id == ctx.params["work_id"],
                PublicationWork.state == LinkState.LINKED,
            )
        )
        return KeyQuery(query=query, columns=EDITION_KEY)

    async def meta(self, db: AsyncSession, ctx: StreamContext) -> Meta:
        query = self.key_query(ctx).query.with_only_columns(func.count())
        return Meta(total=await db.scalar(query) or 0)

    async def rows(
        self, db: AsyncSession, ctx: StreamContext, after: SortKey | None, limit: int
    ) -> list[Row]:
        key_query = self.key_query(ctx)
        query = key_query.query
        if after is not None:
            query = query.where(key_query.after((*after[:2], uuid.UUID(str(after[2])))))
        query = query.order_by(*key_query.ordering()).limit(limit)
        found = await db.scalars(query.execution_options(populate_existing=True))
        return [self._row(publication) for publication in found]

    async def changes(
        self, db: AsyncSession, ctx: StreamContext, event: ChangeEvent
    ) -> list[RowChange]:
        query = self.key_query(ctx).query.where(Publication.id == event.entity_id)
        publication = await db.scalar(query.execution_options(populate_existing=True))
        if publication is None:
            return [RowChange(op="remove", id=str(event.entity_id))]
        return [_upsert(self._row(publication))]

    @staticmethod
    def _row(publication: Publication) -> Row:
        key = (publication.publisher_name, publication.title, str(publication.id))
        model = WorkEditionRow(
            id=str(publication.id),
            key=list(key),
            publisher=publication.publisher_name,
            title=publication.title,
            order_number=publication.order_number,
            ismn=publication.ismn,
            instrumentation=publication.instrumentation,
            grade=publication.grade,
            duration_sec=publication.duration_sec,
            link=publication.link,
            fetched_at=publication.fetched_at,
        )
        return _model_row(model, key)


class SearchesStream:
    """One row per active publisher with the work's last search there and the running job.
    Empty without an active publisher: editors learn nothing else about the registry."""

    name = "publishers.searches"
    entity_types = frozenset({searching.SEARCHES, service.ENTITY, "job"})

    def __init__(self, adapters: dict[str, PublisherAdapter]) -> None:
        self._adapters = adapters

    def allowed(self, session: SessionInfo) -> bool:
        return session.role in (Role.ADMIN, Role.EDITOR)

    def validate(self, params: dict[str, Any]) -> dict[str, Any]:
        return _work_id(params)

    def key_query(self, ctx: StreamContext) -> KeyQuery:
        query = select(Publisher).where(
            Publisher.active.is_(True), Publisher.adapter_type.in_(list(self._adapters))
        )
        return KeyQuery(query=query, columns=KEY)

    async def meta(self, db: AsyncSession, ctx: StreamContext) -> Meta:
        query = self.key_query(ctx).query.with_only_columns(func.count())
        return Meta(total=await db.scalar(query) or 0)

    async def rows(
        self, db: AsyncSession, ctx: StreamContext, after: SortKey | None, limit: int
    ) -> list[Row]:
        key_query = self.key_query(ctx)
        query = key_query.query
        if after is not None:
            query = query.where(key_query.after((after[0], uuid.UUID(str(after[1])))))
        query = query.order_by(*key_query.ordering()).limit(limit)
        publishers = list(await db.scalars(query.execution_options(populate_existing=True)))
        return await self._rows(db, ctx.params["work_id"], publishers)

    async def changes(
        self, db: AsyncSession, ctx: StreamContext, event: ChangeEvent
    ) -> list[RowChange]:
        work_id = ctx.params["work_id"]
        query = self.key_query(ctx).query.execution_options(populate_existing=True)
        if event.entity_type == service.ENTITY:
            publisher = await db.scalar(query.where(Publisher.id == event.entity_id))
            if publisher is None:  # deactivated or deleted
                return [RowChange(op="remove", id=str(event.entity_id))]
            publishers = [publisher]
        elif event.entity_type == "job":
            searched = select(PublisherSearch.publisher_id).where(
                PublisherSearch.work_id == work_id, PublisherSearch.job_id == event.entity_id
            )
            publishers = list(await db.scalars(query.where(Publisher.id.in_(searched))))
        elif event.entity_id == work_id:
            publishers = list(await db.scalars(query))
        else:
            return []
        return [_upsert(row) for row in await self._rows(db, work_id, publishers)]

    async def _rows(
        self, db: AsyncSession, work_id: uuid.UUID, publishers: list[Publisher]
    ) -> list[Row]:
        searches = {
            search.publisher_id: search
            for search in await db.scalars(
                select(PublisherSearch)
                .where(
                    PublisherSearch.work_id == work_id,
                    PublisherSearch.publisher_id.in_([p.id for p in publishers]),
                )
                .execution_options(populate_existing=True)
            )
        }
        running = {
            job_id
            for job_id in {s.job_id for s in searches.values() if s.job_id is not None}
            if await jobs.is_unfinished(db, job_id)
        }
        rows = []
        for publisher in publishers:
            search = searches.get(publisher.id)
            key = (publisher.sort_name, str(publisher.id))
            model = PublisherSearchRow(
                id=str(publisher.id),
                key=list(key),
                publisher=publisher.name,
                outcome=search.outcome if search else None,
                code=search.code if search else None,
                matches=search.matches if search else None,
                searched_at=search.searched_at if search else None,
                job_id=str(search.job_id) if search and search.job_id in running else None,
            )
            rows.append(_model_row(model, key))
        return rows
