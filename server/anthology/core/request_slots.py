"""Request slots per rate-limited target, stored in the database so that a rate limit holds
across all server processes (spec: metadata-lookup; spec: publishers, Fair use).

A reservation moves ``next_slot_at`` with a compare-and-swap update, so two processes never get
the same slot, on PostgreSQL and SQLite alike.
"""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta

from sqlalchemy import String, delete, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.orm import Mapped, mapped_column

from anthology.db import Base
from anthology.db.types import UTCDateTime, utcnow

Clock = Callable[[], datetime]
Sleep = Callable[[float], Awaitable[None]]


class RequestSlot(Base):
    """The next free request slot of a rate-limited target, shared by all server processes."""

    # The name of the table's first user (metadata lookup).
    __tablename__ = "lookup_schedule"

    target: Mapped[str] = mapped_column(String(64), primary_key=True)
    next_slot_at: Mapped[datetime] = mapped_column(UTCDateTime)


class Schedule:
    """Reserves request slots per target; ``interval`` is the time in seconds between two."""

    def __init__(
        self,
        sessionmaker: async_sessionmaker,
        clock: Clock = utcnow,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._clock = clock
        self._sleep = sleep

    async def wait_for_slot(self, target: str, interval: float) -> None:
        """Reserve the next slot and sleep until it has come."""
        while True:
            current = await self._next_slot(target)
            now = self._clock()
            slot = max(now, current)
            if await self._swap(target, current, slot + timedelta(seconds=interval)):
                break
        wait = (slot - now).total_seconds()
        if wait > 0:
            await self._sleep(wait)

    async def try_reserve(self, target: str, interval: float) -> float:
        """Reserve the slot if it is free and return 0; otherwise return the seconds until it
        is free, without reserving or sleeping."""
        while True:
            current = await self._next_slot(target)
            now = self._clock()
            if current > now:
                return (current - now).total_seconds()
            if await self._swap(target, current, now + timedelta(seconds=interval)):
                return 0.0

    async def back_off(self, target: str, seconds: float) -> None:
        """Delay every process's next request to ``target`` (e.g. it reported overload)."""
        while True:
            current = await self._next_slot(target)
            later = self._clock() + timedelta(seconds=seconds)
            if current >= later or await self._swap(target, current, later):
                return

    async def forget(self, target: str) -> None:
        """Remove the row of a target that no longer exists."""
        async with self._sessionmaker() as session, session.begin():
            await session.execute(delete(RequestSlot).where(RequestSlot.target == target))

    async def _next_slot(self, target: str) -> datetime:
        async with self._sessionmaker() as session, session.begin():
            row = await session.get(RequestSlot, target, populate_existing=True)
            if row is not None:
                return row.next_slot_at
            insert = pg_insert if session.bind.dialect.name == "postgresql" else sqlite_insert
            await session.execute(
                insert(RequestSlot)
                .values(target=target, next_slot_at=self._clock())
                .on_conflict_do_nothing(index_elements=["target"])
            )
            return (await session.get_one(RequestSlot, target, populate_existing=True)).next_slot_at

    async def _swap(self, target: str, expected: datetime, new: datetime) -> bool:
        async with self._sessionmaker() as session, session.begin():
            result = await session.execute(
                update(RequestSlot)
                .where(RequestSlot.target == target, RequestSlot.next_slot_at == expected)
                .values(next_slot_at=new)
            )
            return result.rowcount == 1
