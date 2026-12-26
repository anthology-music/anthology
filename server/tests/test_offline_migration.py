"""Migration 0034 keeps the favorites and knows when they were set (change offline-sync 2.1)."""

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from anthology.core.config import Settings
from anthology.db.migrations import downgrade, upgrade
from anthology.db.types import utcnow
from anthology.personal_data.models import Favorite, FavoriteState, FavoriteTarget
from anthology.users.models import Role, User

pytestmark = pytest.mark.usefixtures("clean_db")


async def test_favorites_become_favorite_states(settings: Settings, engine: AsyncEngine) -> None:
    sessions = async_sessionmaker(engine)
    user_id, target_id, marked = uuid.uuid4(), uuid.uuid4(), utcnow()
    await downgrade(engine, settings, "0033")
    try:
        async with sessions() as session, session.begin():
            session.add(User(id=user_id, username="lena", display_name="Lena", role=Role.LISTENER))
            await session.flush()
            session.add(
                Favorite(
                    user_id=user_id,
                    target_type=FavoriteTarget.RELEASE,
                    target_id=target_id,
                    created_at=marked,
                )
            )
    finally:
        await upgrade(engine, settings, "head")

    async with sessions() as session:
        [state] = list(await session.scalars(select(FavoriteState)))

    assert (state.user_id, state.target_type, state.target_id) == (
        user_id,
        FavoriteTarget.RELEASE,
        target_id,
    )
    assert state.favorite is True and state.changed_at == marked
