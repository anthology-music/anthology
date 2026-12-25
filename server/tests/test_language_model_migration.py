"""Migration 0031 keeps the review list, the pages and the editions in both directions (change
publisher-adapters-core-split 2.3)."""

import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from anthology.core.config import Settings
from anthology.core.language_model import LanguageModelUsage
from anthology.db.migrations import downgrade, upgrade
from anthology.db.types import utcnow
from anthology.publishers.models import (
    LinkOrigin,
    LinkState,
    PageOutcome,
    Publication,
    PublicationWork,
    Publisher,
    PublisherExtraction,
    PublisherPage,
)
from anthology.quality_analysis.models import Confidence
from anthology.review.models import (
    ReviewCounter,
    ReviewItem,
    ReviewOrigin,
    ReviewStatus,
    ReviewType,
)
from anthology.works.models import Work, WorkType

pytestmark = pytest.mark.usefixtures("clean_db")

KEPT = ("publishers", "publications", "publication_works", "review_items")


def entry(origin: ReviewOrigin, number: int) -> ReviewItem:
    return ReviewItem(
        id=uuid.uuid4(),
        type=ReviewType.WORK_ASSIGNMENT,
        subject_type="work",
        subject_id=str(uuid.uuid4()),
        origin=origin,
        confidence=Confidence.MEDIUM,
        confidence_rank=1,
        suppression_key=f"{number:064d}",
        status=ReviewStatus.OPEN,
    )


def counter(origin: ReviewOrigin, status: ReviewStatus, value: int) -> ReviewCounter:
    return ReviewCounter(
        type=ReviewType.WORK_ASSIGNMENT,
        origin=origin,
        confidence=Confidence.MEDIUM,
        status=status,
        value=value,
    )


async def fill(engine: AsyncEngine, *, llm: bool) -> None:
    now = utcnow()
    async with async_sessionmaker(engine)() as session, session.begin():
        publisher = Publisher(
            id=uuid.uuid4(),
            name="Example Winds",
            sort_name="example winds",
            website="https://example.org/",
            adapter_type="structured_data",
            confirmed_model_host="model.test" if llm else None,
        )
        work = Work(
            id=uuid.uuid4(),
            title="Harbor Lights",
            sort_title="harbor lights",
            title_key="harbor lights",
            type=WorkType.ARRANGEMENT,
        )
        publication = Publication(
            id=uuid.uuid4(),
            publisher_id=publisher.id,
            publisher_name="Example Winds",
            product_key="k" * 64,
            title="Harbor Lights",
            fetched_at=now,
            from_model=llm,
        )
        session.add_all([publisher, work])
        await session.flush()
        session.add(publication)
        await session.flush()
        session.add_all(
            [
                PublicationWork(
                    publication_id=publication.id,
                    work_id=work.id,
                    state=LinkState.LINKED,
                    origin=LinkOrigin.REVIEW,
                ),
                PublisherPage(
                    publisher_id=publisher.id,
                    url_hash="h" * 64,
                    url="https://example.org/a",
                    outcome=PageOutcome.PAGE,
                    expires_at=now,
                ),
                entry(ReviewOrigin.PUBLISHER, 1),
                counter(ReviewOrigin.PUBLISHER, ReviewStatus.OPEN, 1),
            ]
        )
        if llm:
            session.add_all(
                [
                    entry(ReviewOrigin.LLM, 2),
                    counter(ReviewOrigin.LLM, ReviewStatus.OPEN, 1),
                    counter(ReviewOrigin.LLM, ReviewStatus.REJECTED, 3),
                    PublisherExtraction(publisher_id=publisher.id, key="e" * 64),
                    LanguageModelUsage(day=now.date(), requests=4),
                ]
            )


async def rows(engine: AsyncEngine, query: str) -> list[tuple]:
    async with engine.connect() as connection:
        return [tuple(row) for row in await connection.execute(text(query))]


async def counted(engine: AsyncEngine, tables: tuple[str, ...]) -> dict[str, int]:
    return {
        table: (await rows(engine, f"SELECT count(*) FROM {table}"))[0][0]  # noqa: S608
        for table in tables
    }


COUNTERS = "SELECT origin, status, value FROM review_counters ORDER BY origin, status"
ORIGINS = "SELECT origin FROM review_items ORDER BY suppression_key"


async def test_up_keeps_entries_counters_and_editions_and_empties_the_pages(
    settings: Settings, engine: AsyncEngine
) -> None:
    await fill(engine, llm=False)
    try:
        await downgrade(engine, settings, "0030")
    finally:
        await upgrade(engine, settings, "head")

    assert await counted(engine, KEPT) == dict.fromkeys(KEPT, 1)
    assert await counted(engine, ("publisher_pages",)) == {"publisher_pages": 0}
    assert await rows(engine, ORIGINS) == [("publisher",)]
    assert await rows(engine, COUNTERS) == [("publisher", "open", 1)]
    async with async_sessionmaker(engine)() as session:
        assert await session.scalar(select(Publication.from_model)) is False
        assert await session.scalar(select(Publisher.confirmed_model_host)) is None


async def test_down_gives_entries_of_the_model_to_the_publisher_origin(
    settings: Settings, engine: AsyncEngine
) -> None:
    await fill(engine, llm=True)
    try:
        await downgrade(engine, settings, "0030")

        assert await counted(engine, (*KEPT, "publisher_pages")) == {
            "publishers": 1,
            "publications": 1,
            "publication_works": 1,
            "review_items": 2,
            "publisher_pages": 1,
        }
        assert await rows(engine, ORIGINS) == [("publisher",), ("publisher",)]
        assert await rows(engine, COUNTERS) == [
            ("publisher", "open", 2),
            ("publisher", "rejected", 3),
        ]
    finally:
        await upgrade(engine, settings, "head")

    assert await counted(engine, KEPT) == {**dict.fromkeys(KEPT, 1), "review_items": 2}
