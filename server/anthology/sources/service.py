"""Configured source services: detection, version check and login (spec: sources, Optional
source services, Source status, Source service login; ADR 0017).

``SourceServices`` (one per process) checks every URL of ``ANTHOLOGY_SOURCE_SERVICES`` with
``info`` and ``health`` and stores the state in ``source_services`` with a change entry when it
changes, so every process and client sees the same state. A service that needs a login and
reports that it is logged out is logged in again with the stored, encrypted fields; a device
login needs a person, so such a service is unavailable until an admin confirms a new one. Its
session and a pending login live in the service only.

Calls that change a service's session (logout, login, start of a device login) take the lease
``session_lease_until``, so that they never overlap, also across processes. A logout the service
has not confirmed stays marked (``logout_pending``) and is repeated by every check.
"""

import asyncio
import contextlib
import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Coroutine
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

import httpx
from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from anthology.core.changes import ChangeOperation, ChangeScope, record_change
from anthology.core.config import Settings
from anthology.db.types import utcnow
from anthology.sources import device
from anthology.sources.client import (
    INTERFACE,
    SourceServiceClient,
    SourceServiceError,
    parse_time,
)
from anthology.sources.credentials import Credentials
from anthology.sources.models import SourceCredential, SourceProblem, SourceService
from anthology.sources.schemas import DeviceLoginOut

logger = logging.getLogger(__name__)

ENTITY = "source_service"
INTERVAL_AVAILABLE = 60.0
INTERVAL_UNAVAILABLE = 10.0
LOGIN_FIELDS = "fields"
LOGIN_DEVICE = "device"
# The session lease: how long it is held at most, how long the service calls below it may take
# together, and how long an admin's request waits for it.
LEASE = timedelta(seconds=20)
LEASE_HTTP_SECONDS = 15.0
LEASE_WAIT = 5.0
CHECK_ATTEMPTS = 3

SessionEnd = Literal["ended", "pending", "may_exist"]

TransportFor = Callable[[str], httpx.AsyncBaseTransport | None]


@dataclass
class Observation:
    """What one check found out about a service."""

    info: dict[str, Any] | None = None
    available: bool = False
    logged_in: bool | None = None
    rate_limited_until: datetime | None = None
    problem: SourceProblem | None = None
    message: str | None = None


def _login_method(info: dict[str, Any]) -> str | None:
    login = info.get("login")
    if not login:
        return None
    method = login.get("method") if isinstance(login, dict) else None
    return str(method or LOGIN_FIELDS)[:32]


class Lease:
    """The holder's deadline for calls to the service."""

    def __init__(self) -> None:
        self._deadline = asyncio.get_running_loop().time() + LEASE_HTTP_SECONDS

    async def call[T](self, request: Awaitable[T]) -> T:
        try:
            async with asyncio.timeout_at(self._deadline):
                return await request
        except TimeoutError as error:
            raise SourceServiceError("unreachable", "timeout") from error


# A check that changed the row itself (or lost a race) observes again.
_AGAIN = object()


class SourceServices:
    def __init__(
        self,
        sessionmaker: async_sessionmaker,
        settings: Settings,
        transport_for: TransportFor | None = None,
    ) -> None:
        self.sessionmaker = sessionmaker
        self.urls = settings.source_service_urls
        self.credentials = Credentials(settings.keys_dir)
        self._clients = {
            url: SourceServiceClient(url, transport_for(url) if transport_for else None)
            for url in self.urls
        }
        self._task: asyncio.Task | None = None
        self._background: set[asyncio.Task] = set()
        # Called after every check of a service with its URL, and after a round of checks with
        # None (for services no longer configured): work that waits for a service to answer.
        self.after_check: list[Callable[[str | None], Awaitable[None]]] = []
        self.cleanup_lock = asyncio.Lock()

    def client(self, url: str) -> SourceServiceClient:
        return self._clients[url]

    # --- lifecycle --------------------------------------------------------------------------

    async def start(self) -> None:
        await self.register()
        self._task = asyncio.create_task(self._loop(), name="source-services")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        for task in list(self._background):
            task.cancel()
        await asyncio.gather(*self._background, return_exceptions=True)
        for client in self._clients.values():
            await client.aclose()

    async def _loop(self) -> None:
        while True:
            try:
                states = await self.check_all()
                interval = INTERVAL_AVAILABLE if all(states) else INTERVAL_UNAVAILABLE
            except Exception:
                logger.exception("checking the source services failed")
                interval = INTERVAL_UNAVAILABLE
            await asyncio.sleep(interval)

    async def register(self) -> None:
        """Rows for the configured URLs, in configuration order; others are removed."""
        async with self.sessionmaker() as session, session.begin():
            rows = {row.url: row for row in await session.scalars(select(SourceService))}
            for url, row in rows.items():
                if url not in self._clients:
                    await session.delete(row)
                    await self._changed(session, row.id, ChangeOperation.DELETE)
            for position, url in enumerate(self.urls):
                row = rows.get(url)
                if row is None:
                    row = SourceService(
                        url=url,
                        position=position,
                        capabilities={},
                        available=False,
                        problem=SourceProblem.UNREACHABLE,
                    )
                    session.add(row)
                    await session.flush()
                    await self._changed(session, row.id, ChangeOperation.INSERT)
                elif row.position != position:
                    row.position = position
                    await self._changed(session, row.id)

    async def _changed(
        self, session: AsyncSession, row_id: uuid.UUID, operation=ChangeOperation.UPDATE
    ) -> None:
        await record_change(
            session,
            entity_type=ENTITY,
            entity_id=row_id,
            operation=operation,
            scope=ChangeScope.SHARED,
        )

    # --- checks -----------------------------------------------------------------------------

    async def check_all(self) -> list[bool]:
        states = [await self.check(url) for url in self.urls]
        await self._run_after_check(None)
        return states

    async def _run_after_check(self, url: str | None) -> None:
        """What a hook raises is logged: it must not fail the check, a login or a logout."""
        for hook in self.after_check:
            try:
                await hook(url)
            except Exception:
                logger.exception("work after the check of %s failed", url or "removed services")

    async def _stored_fields(self, service_id: str) -> dict[str, str] | None:
        async with self.sessionmaker() as session:
            row = await session.get(SourceCredential, service_id)
        if row is None:
            return None
        try:
            return self.credentials.decrypt(service_id, row.nonce, row.ciphertext)
        except Exception:  # a lost or replaced key: the admin enters the login again
            logger.warning("stored login of %s cannot be decrypted", service_id)
            return None

    async def _row(self, row_id: uuid.UUID) -> SourceService:
        async with self.sessionmaker() as session:
            return await session.get_one(SourceService, row_id)

    async def _observe(self, row: SourceService) -> Observation | object | None:
        """What the service says now; None if another caller is changing its session (it
        checks afterwards), ``_AGAIN`` if the row changed on the way."""
        client = self._clients[row.url]
        try:
            info = await client.info()
        except SourceServiceError as error:
            return Observation(problem=SourceProblem.UNREACHABLE, message=error.message)
        if info.get("interface") != INTERFACE:
            return Observation(
                info=info,
                problem=SourceProblem.INCOMPATIBLE,
                message=f"interface {info.get('interface')}, supported: {INTERFACE}",
            )
        if row.logout_pending:
            return await self._repeat_logout(row.id, info)
        try:
            health = await client.health()
        except SourceServiceError as error:
            return Observation(info=info, problem=SourceProblem.UNREACHABLE, message=error.message)
        observed = Observation(
            info=info,
            available=bool(health.get("ok", True)),
            logged_in=health.get("logged_in"),
            rate_limited_until=parse_time(health.get("rate_limited_until")),
            problem=None if health.get("ok", True) else SourceProblem.UNREACHABLE,
            message=health.get("message"),
        )
        if not info.get("login") or observed.logged_in is not False:
            return observed
        service_id = str(info.get("id"))
        if _login_method(info) != LOGIN_FIELDS or await self._stored_fields(service_id) is None:
            observed.available = False
            observed.problem = SourceProblem.LOGIN_MISSING
            return observed
        async with self._lease(row.id) as lease:
            if lease is None:
                return None
            # Read again: a logout may have deleted the fields meanwhile.
            fields = await self._stored_fields(service_id)
            if fields is None or (await self._row(row.id)).logout_pending:
                return _AGAIN
            try:
                answer = await lease.call(client.login(fields))
                observed.logged_in = bool(answer.get("logged_in"))
            except SourceServiceError as error:
                observed.logged_in = False
                observed.message = error.message
        if not observed.logged_in:
            observed.available = False
            observed.problem = SourceProblem.LOGIN_FAILED
        return observed

    async def _repeat_logout(
        self, row_id: uuid.UUID, info: dict[str, Any]
    ) -> Observation | object | None:
        async with self._lease(row_id) as lease:
            if lease is None:
                return None
            row = await self._row(row_id)
            if row.logout_pending:
                try:
                    await self._logout_marked(row, lease)
                except SourceServiceError as error:
                    # Unavailable whatever ``health`` says, until the logout got through.
                    problem = (
                        SourceProblem.UNREACHABLE
                        if error.code == "unreachable"
                        else SourceProblem.LOGIN_MISSING
                    )
                    return Observation(info=info, problem=problem, message=error.message)
        return _AGAIN

    async def check(self, url: str) -> bool:
        """Check one service and store its state; returns whether it is available. An
        observation that the row changed under is dropped and repeated."""
        for _attempt in range(CHECK_ATTEMPTS):
            async with self.sessionmaker() as session:
                row = await session.scalar(select(SourceService).where(SourceService.url == url))
            if row is None:
                return False
            before = _snapshot(row)
            observed = await self._observe(row)
            if observed is None:
                break
            if isinstance(observed, Observation) and await self._store(url, before, observed):
                if observed.problem != SourceProblem.INCOMPATIBLE:
                    await self._run_after_check(url)
                return observed.available
        async with self.sessionmaker() as session:
            return bool(
                await session.scalar(
                    select(SourceService.available).where(SourceService.url == url)
                )
            )

    async def _store(self, url: str, before: tuple, observed: Observation) -> bool:
        """Write an observation; False if the row is no longer the observed one."""
        async with self.sessionmaker() as session, session.begin():
            row = await session.scalar(
                select(SourceService).where(SourceService.url == url).with_for_update()
            )
            if row is None:
                return True
            if _snapshot(row) != before:
                return False
            info = observed.info
            if info is not None:
                capabilities = info.get("capabilities") or {}
                login = info.get("login") or None
                row.service_id = str(info.get("id") or "")[:64] or None
                row.name = str(info.get("name") or row.service_id or url)[:128]
                row.source = str(info.get("source") or row.service_id or "")[:64] or None
                row.short = str(info.get("short") or "")[:4] or None
                row.interface = (
                    info.get("interface") if isinstance(info.get("interface"), int) else None
                )
                row.version = str(info.get("version") or "")[:64] or None
                row.capabilities = capabilities if isinstance(capabilities, dict) else {}
                row.login_method = _login_method(info)
                row.login_fields = (
                    list(login.get("fields") or []) if isinstance(login, dict) else None
                )
            row.available = observed.available
            row.logged_in = observed.logged_in
            row.rate_limited_until = observed.rate_limited_until
            row.problem = observed.problem
            row.message = (observed.message or None) and str(observed.message)[:500]
            if _snapshot(row) != before:
                row.checked_at = utcnow()
                await session.flush()
                await self._changed(session, row.id)
        return True

    async def logged_out(self, url: str) -> bool:
        """True if the service must not be used for downloads until a new login."""
        async with self.sessionmaker() as session:
            row = await session.scalar(select(SourceService).where(SourceService.url == url))
        return row is not None and (
            row.logout_pending or row.problem == SourceProblem.LOGIN_MISSING
        )

    def in_background(self, work: Coroutine[Any, Any, None]) -> None:
        """Run work that nobody waits for; it is stopped with the services."""
        task = asyncio.create_task(work, name="source-background")
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    # --- session ----------------------------------------------------------------------------

    @contextlib.asynccontextmanager
    async def _lease(self, row_id: uuid.UUID, wait: float = 0.0) -> AsyncIterator[Lease | None]:
        """The lease on a service's session, or None if it stays taken for ``wait`` seconds."""
        until = asyncio.get_running_loop().time() + wait
        while True:
            now = utcnow()
            value = now + LEASE
            async with self.sessionmaker() as session, session.begin():
                taken = await session.execute(
                    update(SourceService)
                    .where(
                        SourceService.id == row_id,
                        or_(
                            SourceService.session_lease_until.is_(None),
                            SourceService.session_lease_until < now,
                        ),
                    )
                    .values(session_lease_until=value)
                )
            if taken.rowcount:
                break
            if asyncio.get_running_loop().time() >= until:
                yield None
                return
            await asyncio.sleep(0.05)
        try:
            yield Lease()
        finally:
            async with self.sessionmaker() as session, session.begin():
                await session.execute(
                    update(SourceService)
                    .where(SourceService.id == row_id, SourceService.session_lease_until == value)
                    .values(session_lease_until=None)
                )

    async def _reports_logged_out(self, url: str, lease: Lease) -> bool:
        try:
            health = await lease.call(self._clients[url].health())
        except SourceServiceError:
            return False
        return health.get("logged_in") is False

    async def _no_pending_device_login(self, row: SourceService, lease: Lease) -> bool:
        if row.login_method != LOGIN_DEVICE:
            return True
        try:
            await lease.call(self._clients[row.url].cancel_device_login())
        except SourceServiceError as error:
            return error.status in (404, 405)
        return True

    async def _logout_marked(self, row: SourceService, lease: Lease) -> SessionEnd:
        """Log out and clear the marker (under the lease); raises the service's error while
        the session cannot be ended."""
        try:
            await lease.call(self._clients[row.url].logout())
            result: SessionEnd = "ended"
        except SourceServiceError as error:
            logger.info("logout at %s failed: %s", row.url, error.code)
            if error.code == "logout_incomplete":  # a stored session is left
                raise
            logged_out = await self._reports_logged_out(row.url, lease)
            if error.status in (404, 405):  # no logout offered: nothing to repeat
                result = "ended" if logged_out else "may_exist"
            elif logged_out and await self._no_pending_device_login(row, lease):
                result = "ended"
            else:
                raise
        # ``checked_at`` changes with every new logout: one asked for meanwhile stays marked.
        async with self.sessionmaker() as session, session.begin():
            cleared = await session.execute(
                update(SourceService)
                .where(SourceService.id == row.id, SourceService.checked_at == row.checked_at)
                .values(logout_pending=False, checked_at=utcnow())
            )
            if not cleared.rowcount:
                raise SourceServiceError("busy", "the service changed meanwhile")
            await self._changed(session, row.id)
        return result

    # --- login ------------------------------------------------------------------------------

    async def save_login(self, row_id: uuid.UUID, fields: dict[str, str]) -> SourceService:
        """Store a service's login fields encrypted and log it in now. An empty field keeps
        its stored value, so a changed password needs no other field again. An outstanding
        logout comes first; while it fails, nothing is stored."""
        async with self._lease(row_id, LEASE_WAIT) as lease:
            if lease is None:
                raise SourceServiceError("busy", "another login or logout is running")
            row = await self._row(row_id)
            if not row.service_id:
                raise SourceServiceError("unknown_service", "the service has not answered yet")
            if row.logout_pending:
                await self._logout_marked(row, lease)
            kept = await self._stored_fields(row.service_id)
            fields = {**(kept or {}), **{name: value for name, value in fields.items() if value}}
            await self._store_fields(row_id, fields)
            url = row.url
            # A changed login logs in again even if the service still has a session.
            try:
                await lease.call(self._clients[url].login(fields))
            except SourceServiceError as error:
                logger.info("login at %s failed: %s", url, error.message)
        await self.check(url)
        return await self._row(row_id)

    async def _store_fields(self, row_id: uuid.UUID, fields: dict[str, str]) -> None:
        async with self.sessionmaker() as session, session.begin():
            row = await session.get_one(SourceService, row_id, with_for_update=True)
            if row.logout_pending:  # a logout asked for after this login started wins
                raise SourceServiceError("busy", "the service is being logged out")
            nonce, ciphertext = self.credentials.encrypt(row.service_id, fields)
            stored = await session.get(SourceCredential, row.service_id)
            if stored is None:
                session.add(
                    SourceCredential(service_id=row.service_id, nonce=nonce, ciphertext=ciphertext)
                )
            else:
                stored.nonce, stored.ciphertext, stored.updated_at = nonce, ciphertext, utcnow()

    async def forget_login(self, row_id: uuid.UUID) -> SessionEnd:
        """Delete the stored fields and end the session in the service (spec: Source service
        logout). The logout is marked first, so that it is never lost."""
        async with self.sessionmaker() as session, session.begin():
            row = await session.get_one(SourceService, row_id, with_for_update=True)
            incompatible = row.problem == SourceProblem.INCOMPATIBLE
            row.logout_pending = True
            row.available, row.logged_in = False, None
            if not incompatible:
                row.problem, row.message = SourceProblem.LOGIN_MISSING, None
            row.checked_at = utcnow()
            await session.flush()
            if row.service_id:
                await session.execute(
                    delete(SourceCredential).where(SourceCredential.service_id == row.service_id)
                )
            await self._changed(session, row.id)
            url, service_id = row.url, row.service_id
        result: SessionEnd = "pending"
        if not incompatible:  # an incompatible service gets no call
            async with self._lease(row_id, LEASE_WAIT) as lease:
                if lease is not None:
                    row = await self._row(row_id)
                    if row.logout_pending:
                        with contextlib.suppress(SourceServiceError):
                            result = await self._logout_marked(row, lease)
                    # Another caller has ended it meanwhile.
                    elif await self.stored_names(service_id) or await self._reports_logged_out(
                        url, lease
                    ):
                        result = "ended"
                    else:
                        result = "may_exist"
        await self.check(url)
        return result

    async def start_device_login(self, row_id: uuid.UUID) -> DeviceLoginOut:
        """Start a device login, or return the pending one; an outstanding logout comes
        first."""
        async with self._lease(row_id, LEASE_WAIT) as lease:
            if lease is None:
                raise SourceServiceError("busy", "another login or logout is running")
            row = await self._row(row_id)
            logged_out_first = row.logout_pending
            if logged_out_first:
                await self._logout_marked(row, lease)
            answer = await lease.call(self._clients[row.url].start_device_login())
        if logged_out_first:
            await self.check(row.url)
        return device.read_answer(answer)

    async def device_login(self, url: str) -> DeviceLoginOut:
        """The latest device login; once it is done, the service is checked at once."""
        answer = device.read_answer(await self._clients[url].device_login())
        if answer.state == "done":
            await self.check(url)
        return answer

    async def stored_names(self, service_id: str | None) -> list[str]:
        """The names of the stored, non-empty login fields (never their values)."""
        if not service_id:
            return []
        fields = await self._stored_fields(service_id) or {}
        return sorted(name for name, value in fields.items() if value)


def _snapshot(row: SourceService) -> tuple:
    return (
        row.service_id,
        row.name,
        row.source,
        row.short,
        row.interface,
        row.version,
        row.capabilities,
        row.login_method,
        row.login_fields,
        row.available,
        row.logged_in,
        row.rate_limited_until,
        row.problem,
        row.message,
        row.logout_pending,
        row.checked_at,
    )
