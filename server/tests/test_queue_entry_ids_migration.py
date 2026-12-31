"""Migration 0035 keeps the entries of the queues and numbers new ones after them."""

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import inspect, select
from sqlalchemy.ext.asyncio import AsyncEngine

from anthology.core.config import Settings
from anthology.db.migrations import downgrade, upgrade
from anthology.playback.models import PlayQueueEntry
from tests.test_playback import _library, _start
from tests.users_helpers import setup_admin

pytestmark = pytest.mark.usefixtures("clean_db")


async def _entries(app: FastAPI) -> list[tuple]:
    async with app.state.sessionmaker() as session:
        columns = (PlayQueueEntry.id, PlayQueueEntry.queue_id, PlayQueueEntry.track_id)
        rows = await session.execute(select(*columns).order_by(PlayQueueEntry.position))
        return [tuple(row) for row in rows]


async def test_the_queue_survives_and_ids_go_on(
    app: FastAPI, client: AsyncClient, settings: Settings, engine: AsyncEngine
) -> None:
    admin = await setup_admin(client)
    data = await _library(app)
    await _start(client, admin, ids=[str(track.id) for track in data["tracks"]])
    before = await _entries(app)
    # The downgrade keeps the entries. No request at the old revision: the app reads columns
    # that later revisions add.
    await downgrade(engine, settings, "0034")

    await upgrade(engine, settings, "head")

    assert len(before) == 3
    assert await _entries(app) == before
    async with engine.connect() as connection:
        found = await connection.run_sync(
            lambda sync: (
                {index["name"] for index in inspect(sync).get_indexes("play_queue_entries")},
                [
                    key["referred_table"]
                    for key in inspect(sync).get_foreign_keys("play_queue_entries")
                ],
            )
        )
    assert found[0] >= {"ix_play_queue_entries_order", "ix_play_queue_entries_track_id"}
    assert found[1] == ["play_queues"]
    await _start(client, admin, ids=[str(track.id) for track in data["others"]])
    assert min(row[0] for row in await _entries(app)) > max(row[0] for row in before)
