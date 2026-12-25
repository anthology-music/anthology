"""Migration 0030 keeps what refers to publishers: it must not rebuild the table (change
publisher-catalogue-import 2.2)."""

import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from anthology.core.config import Settings
from anthology.db.migrations import downgrade, upgrade
from anthology.db.types import utcnow
from anthology.publishers.matching import title_hash
from anthology.publishers.models import (
    LinkOrigin,
    LinkState,
    PageOutcome,
    Publication,
    PublicationWork,
    Publisher,
    PublisherPage,
    PublisherProfile,
    PublisherSearch,
    PublisherTest,
)
from anthology.publishers.models import TestState as CatalogueTestState
from anthology.works.models import Work, WorkType

pytestmark = pytest.mark.usefixtures("clean_db")

TABLES = (
    "publishers",
    "publisher_tests",
    "publisher_pages",
    "publisher_searches",
    "publisher_profiles",
    "publications",
    "publication_works",
)


async def fill(engine: AsyncEngine) -> None:
    now = utcnow()
    async with async_sessionmaker(engine)() as session, session.begin():
        publisher = Publisher(
            id=uuid.uuid4(),
            name="With Site",
            sort_name="with site",
            website="https://example.org/",
            adapter_type="structured_data",
            active=True,
        )
        archive = Publisher(
            id=uuid.uuid4(),
            name="Archive",
            sort_name="archive",
            website=None,
            adapter_type="catalogue_file",
            active=True,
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
            publisher_name="With Site",
            product_key="k" * 64,
            title="Harbor  LIGHTS",
            fetched_at=now,
        )
        session.add_all([publisher, archive, work])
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
                PublisherTest(
                    publisher_id=publisher.id,
                    query_title="Harbor",
                    config_version=1,
                    website="https://example.org/",
                    adapter_type="structured_data",
                    adapter_config_json="{}",
                    started_at=now,
                    state=CatalogueTestState.OK,
                ),
                PublisherPage(
                    publisher_id=publisher.id,
                    url_hash="h" * 64,
                    url="https://example.org/a",
                    outcome=PageOutcome.PAGE,
                    expires_at=now,
                ),
                PublisherSearch(publisher_id=publisher.id, work_id=work.id),
                PublisherProfile(publisher_id=publisher.id, base_json="{}"),
            ]
        )


async def counted(engine: AsyncEngine) -> dict[str, int]:
    async with engine.connect() as connection:
        return {
            table: await connection.scalar(text(f"SELECT count(*) FROM {table}"))  # noqa: S608
            for table in TABLES
        }


async def websites(engine: AsyncEngine) -> list[tuple]:
    async with engine.connect() as connection:
        rows = await connection.execute(
            text("SELECT name, website, active FROM publishers ORDER BY name")
        )
        return [(name, website, bool(active)) for name, website, active in rows]


async def test_what_refers_to_publishers_survives_both_directions(
    settings: Settings, engine: AsyncEngine
) -> None:
    await fill(engine)
    before = await counted(engine)
    assert before == {table: 2 if table == "publishers" else 1 for table in TABLES}

    try:
        await downgrade(engine, settings, "0029")
        assert await counted(engine) == before
        assert await websites(engine) == [
            ("Archive", "https://invalid.invalid/", False),
            ("With Site", "https://example.org/", True),
        ]
    finally:
        await upgrade(engine, settings, "head")

    # Migration 0031 empties the cache of pages, whose reservation headers are unknown.
    assert await counted(engine) == before | {"publisher_pages": 0}
    assert await websites(engine) == [
        ("Archive", "https://invalid.invalid/", False),
        ("With Site", "https://example.org/", True),
    ]
    async with async_sessionmaker(engine)() as session:
        assert await session.scalar(select(Publication.title_hash)) == title_hash("Harbor Lights")
        assert await session.scalar(select(PublisherSearch.repeat)) is False
