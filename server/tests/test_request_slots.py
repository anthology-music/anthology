"""Request slots shared by all server processes (change publisher-registry 1.1)."""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from anthology.core.config import Settings
from anthology.core.request_slots import RequestSlot, Schedule
from anthology.db import create_engine, create_sessionmaker

pytestmark = pytest.mark.usefixtures("clean_db")

TARGET = "publisher:0f0f0f0f-0f0f-4f0f-8f0f-0f0f0f0f0f0f"


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 1, 1, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
async def other_engine(settings: Settings, engine: AsyncEngine) -> AsyncIterator[AsyncEngine]:
    """The connections of a second server process on the same database."""
    other = create_engine(settings)
    yield other
    await other.dispose()


async def test_only_one_of_two_processes_gets_a_free_slot(
    engine: AsyncEngine, other_engine: AsyncEngine
) -> None:
    clock = Clock()
    first = Schedule(create_sessionmaker(engine), clock)
    second = Schedule(create_sessionmaker(other_engine), clock)

    waits = await asyncio.gather(first.try_reserve(TARGET, 10), second.try_reserve(TARGET, 10))

    assert sorted(waits) == [0.0, 10.0]
    # Asking again reserves nothing: the slot does not move.
    clock.now += timedelta(seconds=4)
    assert await first.try_reserve(TARGET, 10) == 6.0
    assert await second.try_reserve(TARGET, 10) == 6.0
    clock.now += timedelta(seconds=6)
    assert await second.try_reserve(TARGET, 10) == 0.0
    assert await first.try_reserve(TARGET, 10) == 10.0


async def test_back_off_holds_for_every_process_and_forget_removes_the_row(
    engine: AsyncEngine, other_engine: AsyncEngine
) -> None:
    clock = Clock()
    first = Schedule(create_sessionmaker(engine), clock)
    second = Schedule(create_sessionmaker(other_engine), clock)

    await first.back_off(TARGET, 600)
    await second.back_off(TARGET, 60)  # a shorter pause never shortens a longer one
    assert await second.try_reserve(TARGET, 1) == 600.0

    await first.forget(TARGET)
    async with create_sessionmaker(engine)() as session:
        assert await session.get(RequestSlot, TARGET) is None
