"""Offline content (spec: offline): what a user marked for offline use on a device. Which files
a device has is known to its app only."""

import enum
import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, Index, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from anthology.db import Base
from anthology.db.enums import str_enum
from anthology.db.types import UTCDateTime, utcnow


class MarkTarget(enum.StrEnum):
    RELEASE = "release"
    PLAYLIST = "playlist"


class OfflineMark(Base):
    """A mark of the user signed in on a device. ``target_id`` has no foreign key: marks of
    deleted or no longer shared targets are removed with change entries before the commit
    (``offline.service``), which a cascade could not write."""

    __tablename__ = "offline_marks"
    __table_args__ = (Index("ix_offline_marks_target", "target_id", "target_type"),)

    user_device_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("user_devices.id", ondelete="CASCADE"), primary_key=True
    )
    target_type: Mapped[MarkTarget] = mapped_column(
        str_enum(MarkTarget, "target_type"), primary_key=True
    )
    target_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
