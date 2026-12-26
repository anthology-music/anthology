"""Which packages the server offers, and fetching the others (spec: client-apps).

A package is available if a list signed for this server's version covers a file in one of two
folders: the operator's (``ANTHOLOGY_APPS_DIR``, only ever read) or the cache's
(``<cache>/apps/<version>``, filled by the job ``client_apps.fetch``). A file is hashed before it
is first offered and again when its size or times of change differ: the cache volume is shared
with the tagger. All file work runs in threads and no transaction is open during it.

A request for a package inserts its row if missing and locks it, so that requests at the same
time, also in different processes, share one job. Lock order: the row, then the job.
"""

import asyncio
import logging
import os
import shutil
import stat
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import httpx
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from anthology.client_apps import packages
from anthology.client_apps.models import AppPackage
from anthology.client_apps.release_key import RELEASE_KEY
from anthology.core.config import PROJECT_URL, Settings
from anthology.db.types import utcnow
from anthology.jobs import service as jobs
from anthology.jobs.models import FINISHED, JobStatus, PriorityClass

logger = logging.getLogger(__name__)

JOB_TYPE = "client_apps.fetch"
RELEASES_URL = f"{PROJECT_URL}/releases"
# Seconds until the next attempt after the first, second, third … failure in a row.
RETRY_DELAYS = (60, 5 * 60, 15 * 60, 60 * 60)
PART = ".part"


@dataclass(frozen=True)
class ReleaseSource:
    """Where releases come from and whose signature they need: constants, which only tests
    replace (``app.state.release_source``), never the environment."""

    public_key: str = RELEASE_KEY
    download_url: str = f"{RELEASES_URL}/download"
    transport: httpx.AsyncBaseTransport | None = None


class UnknownPackage(Exception):
    pass


class NotOffered(Exception):
    """There are no packages, or none can be fetched; ``code`` says why."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Offer:
    """A verified file."""

    path: Path
    entry: packages.Entry


@dataclass(frozen=True)
class PackageState:
    id: str
    purposes: tuple[str, ...]
    # "available", "not_fetched", "fetching", "failed" or "unavailable".
    state: str
    reason: str | None = None
    job_id: uuid.UUID | None = None
    offer: Offer | None = None
    retry_at: datetime | None = None
    # A request to fetch it would start (or join) a job.
    can_fetch: bool = False


class AppPackages:
    def __init__(
        self, sessionmaker: async_sessionmaker, settings: Settings, source: ReleaseSource
    ) -> None:
        self.sessionmaker = sessionmaker
        self.source = source
        self.version = settings.release_version
        self.downloads = settings.apps_download
        self.manual = settings.apps_path
        self.cache_root = settings.cache_dir / "apps"
        # Verified digests by path and what ``stat`` said then; per process, never trusted
        # for a file whose ``stat`` differs.
        self._digests: dict[Path, tuple[tuple[int, ...], str]] = {}
        self._lists: dict[Path, tuple[tuple, packages.PackageList]] = {}
        self._locks: dict[Path, asyncio.Lock] = {}

    @property
    def reason(self) -> str | None:
        """Why this server offers no packages at all."""
        if not self.version:
            return "no_release"
        try:
            packages.public_key(self.source.public_key)
        except ValueError:
            return "no_release_key"
        return None

    @property
    def cache_folder(self) -> Path:
        return self.cache_root / self.version

    # --- what is there --------------------------------------------------------------------

    async def find(self, package: str) -> tuple[Offer | None, str | None]:
        """The verified file of a package, or why a file that is there is not offered."""
        if package not in packages.PACKAGES:
            raise UnknownPackage(package)
        if self.reason is not None:
            return None, None
        problem = None
        for folder in (self.manual, self.cache_folder):
            listed, list_problem = await asyncio.to_thread(self._read_list, folder)
            if listed is None:
                problem = problem or list_problem
                continue
            entry = listed.packages.get(package)
            if entry is None:
                continue
            path = folder / entry.name
            lock = self._locks.setdefault(path, asyncio.Lock())
            async with lock:  # several requests hash a large file once
                found = await asyncio.to_thread(self._check, path, entry)
            if found is None:
                return Offer(path, entry), None
            if found:
                problem = found
        return None, problem

    def _read_list(self, folder: Path) -> tuple[packages.PackageList | None, str | None]:
        """The accepted list of a folder; (None, None) without one."""
        listed, signature = folder / packages.LIST_NAME, folder / packages.SIGNATURE_NAME
        try:
            if not listed.is_file():
                return None, None
            seen = (_stat_key(listed.stat()), _stat_key(signature.stat()))
            if (cached := self._lists.get(folder)) and cached[0] == seen:
                return cached[1], None
            result = packages.read_list(
                packages.read_limited(listed, packages.LIST_LIMIT),
                packages.read_limited(signature, packages.SIGNATURE_LIMIT),
                self.source.public_key,
                self.version,
            )
        except FileNotFoundError:
            return None, packages.CHECK_FAILED  # the signature is missing
        except OSError:
            logger.warning("cannot read the package list in %s", folder, exc_info=True)
            return None, packages.UNREADABLE
        except packages.ListError as error:
            logger.warning("package list in %s not accepted: %s", folder, error)
            return None, error.code
        self._lists[folder] = (seen, result)
        return result, None

    def _check(self, path: Path, entry: packages.Entry) -> str | None:
        """None if the file is the listed one, "" if there is none, else why not."""
        try:
            info = path.stat()
            if not stat.S_ISREG(info.st_mode):
                return packages.CHECK_FAILED
            if info.st_size != entry.size:
                return packages.CHECK_FAILED
            key = _stat_key(info)
            cached = self._digests.get(path)
            if cached is None or cached[0] != key:
                digest = packages.file_digest(path)
                # Changed while it was read: hash it again next time.
                if _stat_key(path.stat()) != key:
                    return packages.CHECK_FAILED
                self._digests[path] = (key, digest)
                cached = self._digests[path]
        except FileNotFoundError:
            return ""
        except OSError:
            logger.warning("cannot read %s", path, exc_info=True)
            return packages.UNREADABLE
        return None if cached[1] == entry.sha256 else packages.CHECK_FAILED

    async def states(self) -> list[PackageState]:
        """Every package of this version; empty if there are none (``reason``)."""
        if self.reason is not None:
            return []
        found = {package: await self.find(package) for package in packages.PACKAGES}
        async with self.sessionmaker() as session:
            rows = {
                row.package: row
                for row in await session.scalars(
                    select(AppPackage).where(AppPackage.version == self.version)
                )
            }
            statuses = {
                row.package: await jobs.job_status(session, row.job_id)
                for row in rows.values()
                if row.job_id is not None
            }
        return [
            self._state(package, *found[package], rows.get(package), statuses.get(package))
            for package in packages.PACKAGES
        ]

    async def state(self, package: str) -> PackageState:
        offer, problem = await self.find(package)
        async with self.sessionmaker() as session:
            row = await session.get(AppPackage, (package, self.version))
            status = None
            if row is not None and row.job_id is not None:
                status = await jobs.job_status(session, row.job_id)
        return self._state(package, offer, problem, row, status)

    def _state(
        self,
        package: str,
        offer: Offer | None,
        problem: str | None,
        row: AppPackage | None,
        status: JobStatus | None,
    ) -> PackageState:
        def answer(state: str, **values) -> PackageState:
            return PackageState(package, packages.PACKAGES[package], state, **values)

        if offer is not None:
            return answer("available", offer=offer)
        # A paused job is not fetching: a new request replaces it.
        if self.downloads and status in (JobStatus.QUEUED, JobStatus.RUNNING):
            return answer("fetching", job_id=row.job_id)
        waiting = None
        if row is not None and row.next_attempt_at is not None and row.next_attempt_at > utcnow():
            waiting = row.next_attempt_at
        can_fetch = self.downloads and waiting is None
        # An outdated folder of the operator does not matter as long as fetching works.
        if problem in (packages.CHECK_FAILED, packages.UNREADABLE):
            return answer("failed", reason=problem, retry_at=waiting, can_fetch=can_fetch)
        if not self.downloads:
            return answer("unavailable", reason=problem or "switched_off")
        if row is not None and row.last_error is not None:
            return answer("failed", reason=row.last_error, retry_at=waiting, can_fetch=can_fetch)
        return answer("not_fetched", can_fetch=True)

    # --- fetching -------------------------------------------------------------------------

    async def request(self, package: str, user_id: uuid.UUID) -> PackageState:
        """A user asks for a package: start fetching it unless it is there, being fetched or
        waiting after a failure."""
        if package not in packages.PACKAGES:
            raise UnknownPackage(package)
        if self.reason is not None:
            raise NotOffered(self.reason)
        offer, _problem = await self.find(package)
        if offer is not None:
            return await self.state(package)
        if not self.downloads:
            raise NotOffered("switched_off")
        async with self.sessionmaker() as session, session.begin():
            row = await self.locked_row(session, package, self.version, create=True)
            status = None
            if row.job_id is not None:
                status = await jobs.job_status(session, row.job_id)
            shared = status in (JobStatus.QUEUED, JobStatus.RUNNING)
            waiting = row.next_attempt_at is not None and row.next_attempt_at > utcnow()
            if not shared and not waiting:
                if status is not None and status not in FINISHED:
                    # Paused: only its creator could resume it.
                    await jobs.stop_job(session, row.job_id)
                job = await jobs.create_job(
                    session,
                    type_=JOB_TYPE,
                    title=f"Fetch app package {package} {self.version}",
                    items=[package],
                    created_by=user_id,
                    params={"package": package, "version": self.version},
                    # So that an import does not block it.
                    priority_class=PriorityClass.INTERACTIVE,
                )
                row.job_id = job.id
                row.last_error = None
                row.next_attempt_at = None
        return await self.state(package)

    async def locked_row(
        self, session: AsyncSession, package: str, version: str, *, create: bool = False
    ) -> AppPackage | None:
        if create:
            insert = pg_insert if session.bind.dialect.name == "postgresql" else sqlite_insert
            await session.execute(
                insert(AppPackage)
                .values(package=package, version=version, failures=0)
                .on_conflict_do_nothing(index_elements=["package", "version"])
            )
        return await session.get(
            AppPackage, (package, version), with_for_update=True, populate_existing=True
        )

    async def record(self, package: str, job_id: uuid.UUID, error: str | None) -> None:
        """The outcome of a job: nothing is recorded for a job that was replaced or
        cancelled."""
        async with self.sessionmaker() as session, session.begin():
            row = await self.locked_row(session, package, self.version)
            if row is None or row.job_id != job_id:
                return
            job = await jobs.lock_job(session, job_id)
            if job is None or job.status in FINISHED:
                return
            row.last_error = error
            if error is None:
                row.failures, row.next_attempt_at = 0, None
                return
            row.failures += 1
            delay = RETRY_DELAYS[min(row.failures, len(RETRY_DELAYS)) - 1]
            row.next_attempt_at = utcnow() + timedelta(seconds=delay)

    # --- clean-up -------------------------------------------------------------------------

    async def cleanup(self) -> None:
        """Remove what other versions left (rows and folders) and the temporary files of jobs
        that have ended. The operator's folder is never touched."""
        async with self.sessionmaker() as session, session.begin():
            await session.execute(delete(AppPackage).where(AppPackage.version != self.version))
        folders = await asyncio.to_thread(self._cache_folders)
        for folder, parts in folders:
            running = False
            for part, job_id in parts:
                async with self.sessionmaker() as session:
                    if job_id is not None and await jobs.is_unfinished(session, job_id):
                        running = True
                        continue
                await asyncio.to_thread(part.unlink, missing_ok=True)
            if folder.name != self.version and not running:
                await asyncio.to_thread(shutil.rmtree, folder, ignore_errors=True)

    def _cache_folders(self) -> list[tuple[Path, list[tuple[Path, uuid.UUID | None]]]]:
        try:
            entries = list(os.scandir(self.cache_root))
        except FileNotFoundError:
            return []
        manual = self.manual.resolve()
        result = []
        for entry in entries:
            folder = Path(entry.path)
            resolved = folder.resolve()
            if not entry.is_dir(follow_symlinks=False) or manual.is_relative_to(resolved):
                continue
            result.append((folder, [(part, part_job(part)) for part in folder.glob(f".*{PART}")]))
        return result


def part_name(job_id: uuid.UUID) -> str:
    """A temporary file of its own, which names its job."""
    return f".{job_id.hex}.{uuid.uuid4().hex}{PART}"


def part_job(path: Path) -> uuid.UUID | None:
    try:
        return uuid.UUID(hex=path.name.split(".")[1])
    except (ValueError, IndexError):
        return None


def _stat_key(info: os.stat_result) -> tuple[int, ...]:
    return (info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
