"""Change log (outbox) and audit log.

Every write inserts a change log entry in the same transaction. The entry has no change
sequence number yet: the sequencer numbers committed entries afterwards, so numbers appear
in commit order (see ``anthology/sync/sequencer.py`` and ADR 0003). Writes to shared data
also write an audit log entry.
"""

import enum
import json
import uuid
from collections.abc import Callable, Iterable
from contextvars import ContextVar
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, Identity, Integer, String, Text, Uuid, insert, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from anthology.db import Base
from anthology.db.enums import str_enum
from anthology.db.types import UTCDateTime, utcnow

# SQLite only autoincrements an INTEGER PRIMARY KEY.
IdType = BigInteger().with_variant(Integer(), "sqlite")


class ChangeScope(enum.StrEnum):
    SHARED = "shared"
    USER = "user"
    DEVICE = "device"


class ChangeOperation(enum.StrEnum):
    INSERT = "insert"
    UPDATE = "update"
    DELETE = "delete"


class ChangeLog(Base):
    __tablename__ = "change_log"

    id: Mapped[int] = mapped_column(IdType, Identity(), primary_key=True)
    change_seq: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    entity_type: Mapped[str] = mapped_column(String(64))
    entity_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    operation: Mapped[ChangeOperation] = mapped_column(str_enum(ChangeOperation, "operation"))
    scope: Mapped[ChangeScope] = mapped_column(str_enum(ChangeScope, "scope"))
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    device_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    changed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    entity_type: Mapped[str] = mapped_column(String(64))
    entity_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    action: Mapped[str] = mapped_column(String(64))
    diff_json: Mapped[str] = mapped_column(Text, default="{}")
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    change_set_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


# Called with the session, the entity type and the IDs of every change entry written, in the
# writing transaction (e.g. the search index collects the documents to rewrite).
ChangeListener = Callable[[AsyncSession, str, list[uuid.UUID]], None]
_listeners: list[ChangeListener] = []


def add_change_listener(listener: ChangeListener) -> None:
    if listener not in _listeners:
        _listeners.append(listener)


def _notify(session: AsyncSession, entity_type: str, entity_ids: list[uuid.UUID]) -> None:
    for listener in _listeners:
        listener(session, entity_type, entity_ids)


async def record_change(
    session: AsyncSession,
    *,
    entity_type: str,
    entity_id: uuid.UUID,
    operation: ChangeOperation,
    scope: ChangeScope,
    owner_user_id: uuid.UUID | None = None,
    device_id: uuid.UUID | None = None,
) -> None:
    """Write a change log entry in the current transaction; the sequencer numbers it later."""
    entry = ChangeLog(
        entity_type=entity_type,
        entity_id=entity_id,
        operation=operation,
        scope=scope,
        owner_user_id=owner_user_id,
        device_id=device_id,
    )
    session.add(entry)
    await session.flush()
    _notify(session, entity_type, [entity_id])
    if session.bind.dialect.name == "postgresql":
        # Delivered on commit; wakes the sequencer immediately.
        await session.execute(text("SELECT pg_notify('anthology_changes', '')"))


async def record_changes(
    session: AsyncSession,
    *,
    entity_type: str,
    entity_ids: Iterable[uuid.UUID],
    operation: ChangeOperation,
    scope: ChangeScope,
    owner_user_id: uuid.UUID | None = None,
) -> int:
    """Bulk variant of ``record_change`` for many rows (one insert, one notification).

    Returns the number of entries written.
    """
    now = utcnow()
    rows = [
        {
            "entity_type": entity_type,
            "entity_id": entity_id,
            "operation": operation,
            "scope": scope,
            "owner_user_id": owner_user_id,
            "changed_at": now,
        }
        for entity_id in dict.fromkeys(entity_ids)
    ]
    if not rows:
        return 0
    await session.execute(insert(ChangeLog), rows)
    _notify(session, entity_type, [row["entity_id"] for row in rows])
    if session.bind.dialect.name == "postgresql":
        await session.execute(text("SELECT pg_notify('anthology_changes', '')"))
    return len(rows)


# The change set (tagging) that audit rows written in this context belong to.
current_change_set: ContextVar[uuid.UUID | None] = ContextVar("current_change_set", default=None)


async def record_audit(
    session: AsyncSession,
    *,
    entity_type: str,
    entity_id: uuid.UUID,
    action: str,
    user_id: uuid.UUID | None,
    diff: dict[str, Any] | None = None,
) -> None:
    session.add(
        AuditLog(
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            user_id=user_id,
            diff_json=json.dumps(diff or {}, default=str, sort_keys=True),
            change_set_id=current_change_set.get(),
        )
    )


async def record_audits(
    session: AsyncSession,
    *,
    entity_type: str,
    entries: Iterable[tuple[uuid.UUID, dict[str, Any]]],
    action: str,
    user_id: uuid.UUID | None,
) -> None:
    """Bulk variant of ``record_audit``: one insert for ``(entity_id, diff)`` pairs."""
    now = utcnow()
    rows = [
        {
            "entity_type": entity_type,
            "entity_id": entity_id,
            "action": action,
            "user_id": user_id,
            "diff_json": json.dumps(diff, default=str, sort_keys=True),
            "change_set_id": current_change_set.get(),
            "at": now,
        }
        for entity_id, diff in entries
    ]
    if rows:
        await session.execute(insert(AuditLog), rows)
