"""Migration 0037 keeps the sign-ins and what belongs to them (change
interrupted-sign-in-renewal 1)."""

import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from anthology.core.config import Settings
from anthology.db.migrations import downgrade, upgrade
from anthology.users.models import (
    Device,
    DeviceType,
    Role,
    User,
    UserDevice,
    UserDeviceSettings,
)

pytestmark = pytest.mark.usefixtures("clean_db")


async def test_sign_ins_survive_the_new_columns(settings: Settings, engine: AsyncEngine) -> None:
    sessions = async_sessionmaker(engine)
    user_id, device_id, user_device_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    async with sessions() as session, session.begin():
        session.add(User(id=user_id, username="lena", display_name="Lena", role=Role.LISTENER))
        session.add(Device(id=device_id, name="Phone", type=DeviceType.MOBILE))
        await session.flush()
        session.add(
            UserDevice(
                id=user_device_id,
                user_id=user_id,
                device_id=device_id,
                refresh_token_hash="a" * 64,
                previous_refresh_token_hash="b" * 64,
                renewal=3,
            )
        )
        await session.flush()
        session.add(UserDeviceSettings(user_device_id=user_device_id))

    try:
        await downgrade(engine, settings, "0036")
        async with engine.connect() as connection:
            kept = await connection.scalar(text("SELECT refresh_token_hash FROM user_devices"))
        assert kept == "a" * 64
    finally:
        await upgrade(engine, settings, "head")

    async with sessions() as session:
        [row] = list(await session.scalars(select(UserDevice)))
        assert (row.refresh_token_hash, row.previous_refresh_token_hash, row.renewal) == (
            "a" * 64,
            None,
            0,
        )
        assert await session.get(UserDeviceSettings, user_device_id) is not None
