"""State of fetching the packages of the apps (spec: client-apps, Source of the packages).

Whether a package is available follows from the verified file, and whether it is being fetched
from its job; neither is stored (the cache volume may be emptied and a job cancelled). The row
of a package and version serialises the requests for it and keeps what a failed job cannot tell.
"""

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from anthology.db import Base
from anthology.db.types import UTCDateTime


class AppPackage(Base):
    __tablename__ = "app_packages"

    package: Mapped[str] = mapped_column(String(32), primary_key=True)
    version: Mapped[str] = mapped_column(String(64), primary_key=True)
    # The job that fetched it last; the job may be gone or finished.
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL"), index=True
    )
    # Failed attempts in a row (the pause after a failure grows with them).
    failures: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(String(32))
    next_attempt_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
