import asyncio
import gc
import sqlite3
from contextlib import closing

from sqlalchemy.ext.asyncio import AsyncEngine


async def unlocked(engine: AsyncEngine) -> None:
    """Wait until a task cancelled during a write no longer locks the SQLite database.

    Its connection is closed in a thread of its own, and SQLite keeps the lock of a closed
    connection until its last statement is garbage-collected. A single ``gc.collect()`` can come
    before the thread is done.
    """
    if engine.dialect.name != "sqlite":
        return
    async with asyncio.timeout(10):
        while _locked(engine.url.database):  # noqa: ASYNC110  (nothing signals the release)
            await asyncio.sleep(0.02)


def _locked(path: str) -> bool:
    gc.collect()
    with closing(sqlite3.connect(path, timeout=0, isolation_level=None)) as connection:
        try:
            connection.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError:
            return True
        connection.execute("ROLLBACK")
    return False
