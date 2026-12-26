"""API shapes of the apps (spec: client-apps). An older app uses them to update itself, so
fields are only ever added."""

import uuid
from datetime import datetime

from pydantic import BaseModel


class PackageOut(BaseModel):
    id: str
    # "install", "update" or both.
    purposes: list[str]
    # "available", "not_fetched", "fetching", "failed" or "unavailable".
    state: str
    reason: str | None = None
    # While fetching: the job whose items report progress (stream ``job.items``).
    job_id: uuid.UUID | None = None
    # When available: the file and a signed address for it, valid for a short time.
    name: str | None = None
    size: int | None = None
    url: str | None = None
    # After a failure: not before this time.
    retry_at: datetime | None = None
    can_fetch: bool = False


class AppsOut(BaseModel):
    # The release of this server; null if it runs none.
    version: str | None
    # Why there are no packages at all: "no_release" or "no_release_key".
    reason: str | None
    releases_url: str
    packages: list[PackageOut]


class UpdateOut(BaseModel):
    """The answer Tauri's updater reads."""

    version: str
    url: str
    signature: str


class AuthorityOut(BaseModel):
    name: str
    fingerprint_sha256: str
    not_valid_after: datetime
    expired: bool
    url: str
