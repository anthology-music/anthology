"""Download orders (spec: sources, Download orders, Downloads enter the library; changes
external-source-services 3.2 and effective-quality-duplicate-checks 3.1/3.2).

An order is a job ``source_download`` with one item per track. Tracks already present are
finished at once; the first item that needs a download asks the service to download all of them
into ``<first import root>/anthology-downloads/<order id>``, and every item follows its track in
the service's task. While the source is logged out or the service cannot be asked, the order's
items wait and the job frees its slot. After the last item the order folder is imported
(managed, ``move``) by an
import that confirms itself; when that import ends, the order items take the outcomes of their
files and the new originals get their source. A cancelled order imports the tracks downloaded
so far from a folder of their own, and its download folder is deleted once the service has
stopped.
"""

import asyncio
import contextlib
import logging
import shutil
import uuid
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any, Literal

from sqlalchemy import ColumnElement, and_, event, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from anthology.core.changes import ChangeOperation, ChangeScope, record_change, record_changes
from anthology.core.config import Settings
from anthology.db.types import utcnow
from anthology.jobs import service as jobs
from anthology.jobs.handlers import ItemContext, ItemResult
from anthology.jobs.models import ItemOutcome, Job, JobItem, PriorityClass
from anthology.library.models import AudioFile, Track
from anthology.library_import import paths as import_paths
from anthology.library_import import service as imports
from anthology.library_import.models import ImportItem, ImportMode, ImportResult, LibraryImport
from anthology.sources import duplicates
from anthology.sources.client import SourceServiceError
from anthology.sources.models import (
    DownloadOrder,
    DownloadOrderItem,
    OrderItemState,
    OrderStatus,
    Source,
    SourceService,
    WaitingReason,
)
from anthology.sources.service import SourceServices

logger = logging.getLogger(__name__)

JOB_TYPE = "source_download"
ORDER = "download_order"
ORDER_ITEM = "download_order_item"
DOWNLOADS = "anthology-downloads"
POLL_SECONDS = 2.0
# The message of a cancelled order and of its items (the client shows them as cancelled).
CANCELLED = "cancelled"
# How long a job that waits for a login or for its service leaves its slot to others.
WAIT_SECONDS = 30.0
# Items whose track is still to be downloaded.
OPEN = [OrderItemState.QUEUED, OrderItemState.RUNNING, OrderItemState.WAITING]
# Key in the sessions' ``info`` of the arguments of the clean-up after a cancel:
# (sessionmaker, ``SourceServices``, settings).
CLEAN_UP = "source_orders"

# What an import result means for a downloaded track (spec: Downloads enter the library).
OUTCOMES = {
    ImportResult.NEW: ItemOutcome.NEW,
    ImportResult.REPLACES_LOWER_QUALITY: ItemOutcome.REPLACED,
    ImportResult.ALREADY_PRESENT: ItemOutcome.NOT_BETTER_THAN_EXISTING,
    ImportResult.DUPLICATE_IN_SOURCE: ItemOutcome.NOT_BETTER_THAN_EXISTING,
    ImportResult.SKIPPED: ItemOutcome.NOT_BETTER_THAN_EXISTING,
    ImportResult.NEEDS_REVIEW: ItemOutcome.NEEDS_REVIEW,
    ImportResult.SUSPICIOUS_QUALITY: ItemOutcome.NEEDS_REVIEW,
    ImportResult.BROKEN: ItemOutcome.FAILED,
}
# Files the import did not take: removed with the download folder.
DISCARDED = frozenset(
    {
        ImportResult.ALREADY_PRESENT,
        ImportResult.DUPLICATE_IN_SOURCE,
        ImportResult.SKIPPED,
        ImportResult.BROKEN,
    }
)


class OrderError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def downloads_root(settings: Settings) -> Path:
    return settings.import_root_paths[0] / DOWNLOADS


async def order_changed(
    session: AsyncSession, order_id: uuid.UUID, operation=ChangeOperation.UPDATE
) -> None:
    await record_change(
        session,
        entity_type=ORDER,
        entity_id=order_id,
        operation=operation,
        scope=ChangeScope.SHARED,
    )


async def item_changed(session: AsyncSession, item_id: uuid.UUID) -> None:
    await record_change(
        session,
        entity_type=ORDER_ITEM,
        entity_id=item_id,
        operation=ChangeOperation.UPDATE,
        scope=ChangeScope.SHARED,
    )


# --- creating orders ------------------------------------------------------------------------


async def create(
    session: AsyncSession,
    services: SourceServices,
    settings: Settings,
    *,
    service: SourceService,
    ref: str,
    tracks: list[str],
    quality: str,
    created_by: uuid.UUID,
) -> DownloadOrder:
    """An order of ``tracks`` (refs) of the resolved item ``ref``. The tracks are resolved
    again, so the order never trusts client data, and checked against the library."""
    if not service.available:
        raise OrderError("service_unavailable")
    try:
        answer = await services.client(service.url).resolve(ref=ref)
    except SourceServiceError as error:
        raise OrderError(error.code) from error
    wanted = set(tracks)
    resolved = [
        t for t in answer.get("tracks") or [] if isinstance(t, dict) and t.get("ref") in wanted
    ]
    if not resolved:
        raise OrderError("no_tracks")
    item = answer.get("item") or {}
    order_id = uuid.uuid4()
    order = DownloadOrder(
        id=order_id,
        service_url=service.url,
        service_name=service.name or service.url,
        source=service.source or service.service_id or "source",
        short=service.short,
        title=str(item.get("title") or resolved[0].get("album") or resolved[0].get("title"))[:512],
        url=item.get("url"),
        quality=quality,
        status=OrderStatus.DOWNLOADING,
        folder=str(downloads_root(settings) / str(order_id)),
        created_by=created_by,
        created_at=utcnow(),
    )
    session.add(order)
    items = []
    for position, track in enumerate(resolved):
        existing = await duplicates.check(session, track)
        present = existing.status == duplicates.DuplicateStatus.PRESENT
        items.append(
            DownloadOrderItem(
                order_id=order_id,
                position=position,
                ref=str(track["ref"])[:256],
                title=str(track.get("title") or "")[:512],
                artist=(str(track["artist"])[:512] if track.get("artist") else None),
                album=(str(track["album"])[:512] if track.get("album") else None),
                duration_ms=track.get("duration_ms")
                if isinstance(track.get("duration_ms"), int)
                else None,
                isrc=(str(track["isrc"])[:16] if track.get("isrc") else None),
                offered=track.get("offered") if isinstance(track.get("offered"), dict) else None,
                duplicate=existing.status.value,
                state=OrderItemState.SKIPPED if present else OrderItemState.QUEUED,
                progress=1.0 if present else 0.0,
                outcome=ItemOutcome.ALREADY_PRESENT if present else None,
            )
        )
    session.add_all(items)
    await session.flush()
    job = await jobs.create_job(
        session,
        type_=JOB_TYPE,
        title=f"{order.service_name}: {order.title}"[:256],
        items=[item.title or item.ref for item in items],
        created_by=created_by,
        params={"order_id": str(order_id)},
        priority_class=PriorityClass.INTERACTIVE,
    )
    order.job_id = job.id
    await session.flush()
    await order_changed(session, order_id, ChangeOperation.INSERT)
    return order


# --- the download job -------------------------------------------------------------------------


class SourceDownloadHandler:
    type = JOB_TYPE
    parallel_items = 1

    def __init__(self) -> None:
        self._bound: tuple[async_sessionmaker, SourceServices, Settings] | None = None

    def bind(self, sessionmaker: async_sessionmaker, services: SourceServices, settings: Settings):
        self._bound = (sessionmaker, services, settings)
        sessionmaker.configure(info={CLEAN_UP: self._bound})
        services.after_check.append(partial(clean_up_pending, *self._bound))

    async def run_item(self, ctx: ItemContext) -> ItemResult:
        if self._bound is None:
            raise RuntimeError("source download handler is not bound")
        sessionmaker, services, settings = self._bound
        order_id = uuid.UUID(ctx.params["order_id"])
        result = await self._track(ctx, sessionmaker, services, order_id)
        # The order ends only after the last item has: not while it waits or is stopped.
        if result.wait_seconds is not None or await ctx.cancelled():
            return result
        async with sessionmaker() as session:
            count = await session.scalar(
                select(func.count()).where(DownloadOrderItem.order_id == order_id)
            )
        if ctx.position == (count or 0) - 1:
            await finish_downloads(sessionmaker, settings, order_id)
        return result

    async def _track(
        self,
        ctx: ItemContext,
        sessionmaker: async_sessionmaker,
        services: SourceServices,
        order_id: uuid.UUID,
    ) -> ItemResult:
        async with sessionmaker() as session:
            item = await session.scalar(
                select(DownloadOrderItem).where(
                    DownloadOrderItem.order_id == order_id,
                    DownloadOrderItem.position == ctx.position,
                )
            )
            order = await session.get(DownloadOrder, order_id)
        if item is None or order is None:
            return ItemResult(outcome=ItemOutcome.FAILED, message="order removed", failed=True)
        if item.state == OrderItemState.SKIPPED:
            return ItemResult(outcome=ItemOutcome.ALREADY_PRESENT)
        if item.state in (OrderItemState.DOWNLOADED, OrderItemState.DONE):
            return ItemResult(result={"file": item.file})
        client = services.client(order.service_url) if order.service_url in services.urls else None
        if client is None:
            return await _item_failed(sessionmaker, item.id, "service no longer configured")
        while True:
            if await ctx.cancelled():
                return ItemResult(message="cancelled")
            # No download uses a session an admin has ended.
            if await services.logged_out(order.service_url):
                return await _wait(sessionmaker, order_id, WaitingReason.LOGIN_MISSING)
            task_id = None
            try:
                task_id = await _ensure_task(sessionmaker, client, order_id)
                if task_id is None:
                    await asyncio.sleep(POLL_SECONDS)
                    continue
                task = await client.task(task_id)
            except SourceServiceError as error:
                if error.code == "not_found":
                    if task_id is None:
                        await asyncio.sleep(POLL_SECONDS)
                    else:
                        # The service lost the task (e.g. a restart): ask for what is missing.
                        await _forget_task(sessionmaker, order_id, task_id)
                    continue
                if error.code == "rate_limited":
                    # Short: the job keeps its slot.
                    await _item_state(
                        sessionmaker,
                        item.id,
                        OrderItemState.WAITING,
                        item.progress,
                        reason=WaitingReason.RATE_LIMITED,
                    )
                    await asyncio.sleep(POLL_SECONDS)
                    continue
                if error.code == "login_required":
                    return await _wait(sessionmaker, order_id, WaitingReason.LOGIN_MISSING)
                return await _wait(sessionmaker, order_id, None, f"service: {error.code}")
            entry = next(
                (
                    e
                    for e in task.get("items") or []
                    if isinstance(e, dict) and e.get("ref") == item.ref
                ),
                None,
            )
            state = str((entry or {}).get("state") or "queued")
            progress = float((entry or {}).get("progress") or 0.0)
            no_session = (
                task.get("state") == "waiting" and task.get("waiting_reason") == "login_required"
            )
            # The service may be ahead of the followed item: a cancel keeps what is downloaded.
            await _record_downloads(sessionmaker, order_id, task)
            if not no_session:
                await _continue_order(sessionmaker, order_id)
            if state == "done" and entry and entry.get("file"):
                await ctx.report(1.0)
                return ItemResult(result={"file": entry["file"]})
            if state == "failed" or (entry is None and task.get("state") in ("done", "failed")):
                message = str((entry or {}).get("message") or "download failed")
                return await _item_failed(sessionmaker, item.id, message)
            if no_session:
                return await _wait(sessionmaker, order_id, WaitingReason.LOGIN_MISSING)
            waiting = state == "waiting" or task.get("state") == "waiting"
            await _item_state(
                sessionmaker,
                item.id,
                OrderItemState.WAITING if waiting else OrderItemState.RUNNING,
                progress,
                reason=WaitingReason.RATE_LIMITED if waiting else None,
            )
            until = task.get("waiting_until")
            await ctx.report(progress, f"waiting until {until}" if waiting and until else None)
            await asyncio.sleep(POLL_SECONDS)


async def _downloading(session: AsyncSession, order_id: uuid.UUID) -> DownloadOrder | None:
    """The order, locked, while it still downloads (a cancel ends it)."""
    # A write first: it locks the row on PostgreSQL and the database on SQLite, so no cancel
    # can commit between this check and the caller's changes.
    held = await session.execute(
        update(DownloadOrder)
        .where(DownloadOrder.id == order_id, DownloadOrder.status == OrderStatus.DOWNLOADING)
        .values(status=OrderStatus.DOWNLOADING)
    )
    if not held.rowcount:
        return None
    return await session.get_one(DownloadOrder, order_id, populate_existing=True)


async def _open_items(session: AsyncSession, order_id: uuid.UUID) -> list[DownloadOrderItem]:
    return list(
        await session.scalars(
            select(DownloadOrderItem)
            .where(DownloadOrderItem.order_id == order_id, DownloadOrderItem.state.in_(OPEN))
            .order_by(DownloadOrderItem.position)
        )
    )


async def _items_changed(
    session: AsyncSession, order_id: uuid.UUID, items: list[DownloadOrderItem]
) -> None:
    """Change entries for changed items (none: nothing is written)."""
    if not items:
        return
    await session.flush()
    for item in items:
        await item_changed(session, item.id)
    await order_changed(session, order_id)


async def _wait(
    sessionmaker: async_sessionmaker,
    order_id: uuid.UUID,
    reason: WaitingReason | None,
    message: str = "waiting for the login",
) -> ItemResult:
    """Let every unfinished item of the order wait and ask the job to free its slot. A missing
    login stays the reason while the service cannot be asked."""
    async with sessionmaker() as session, session.begin():
        if await _downloading(session, order_id) is not None:
            changed = []
            for item in await _open_items(session, order_id):
                kept = item.waiting_reason == WaitingReason.LOGIN_MISSING
                new = reason or (WaitingReason.LOGIN_MISSING if kept else None)
                if item.state != OrderItemState.WAITING or item.waiting_reason != new:
                    item.state, item.waiting_reason = OrderItemState.WAITING, new
                    changed.append(item)
            await _items_changed(session, order_id, changed)
    return ItemResult(message=message, wait_seconds=WAIT_SECONDS)


async def _continue_order(sessionmaker: async_sessionmaker, order_id: uuid.UUID) -> None:
    """The service answers and is logged in: items that waited for that are queued again."""
    async with sessionmaker() as session, session.begin():
        if await _downloading(session, order_id) is None:
            return
        changed = []
        for item in await _open_items(session, order_id):
            if (
                item.state == OrderItemState.WAITING
                and item.waiting_reason != WaitingReason.RATE_LIMITED
            ):
                item.state, item.waiting_reason = OrderItemState.QUEUED, None
                changed.append(item)
        await _items_changed(session, order_id, changed)


def _finished(task: dict[str, Any]) -> dict[str, str]:
    """ref -> file of the tracks a task reports as done."""
    return {
        str(entry.get("ref")): str(entry["file"])
        for entry in task.get("items") or []
        if isinstance(entry, dict) and entry.get("state") == "done" and entry.get("file")
    }


async def _record_downloads(
    sessionmaker: async_sessionmaker, order_id: uuid.UUID, task: dict[str, Any]
) -> None:
    """Every unfinished item whose track the task reports as done is downloaded."""
    if not (finished := _finished(task)):
        return
    async with sessionmaker() as session, session.begin():
        if await _downloading(session, order_id) is None:
            return
        changed = []
        for item in await _open_items(session, order_id):
            if item.ref in finished:
                _downloaded(item, finished[item.ref])
                changed.append(item)
        await _items_changed(session, order_id, changed)


def _downloaded(item: DownloadOrderItem, file: str) -> None:
    item.state, item.file, item.progress = OrderItemState.DOWNLOADED, file, 1.0
    item.waiting_reason, item.message = None, None


async def _item_state(
    sessionmaker: async_sessionmaker,
    item_id: uuid.UUID,
    state: OrderItemState,
    progress: float,
    reason: WaitingReason | None = None,
) -> None:
    async with sessionmaker() as session, session.begin():
        item = await session.get_one(DownloadOrderItem, item_id)
        if await _downloading(session, item.order_id) is None:
            return
        await session.refresh(item)
        if (
            item.state == state
            and item.waiting_reason == reason
            and abs(item.progress - progress) < 0.01
        ):
            return
        item.state, item.progress, item.waiting_reason = state, progress, reason
        await session.flush()
        await item_changed(session, item.id)
        await order_changed(session, item.order_id)


async def _item_failed(sessionmaker: async_sessionmaker, item_id: uuid.UUID, message: str):
    async with sessionmaker() as session, session.begin():
        item = await session.get_one(DownloadOrderItem, item_id)
        if await _downloading(session, item.order_id) is not None:
            item.state, item.outcome = OrderItemState.FAILED, ItemOutcome.FAILED
            item.waiting_reason, item.message = None, message
            await session.flush()
            await item_changed(session, item.id)
            await order_changed(session, item.order_id)
    return ItemResult(outcome=ItemOutcome.FAILED, message=message[:500], failed=True)


async def _ensure_task(sessionmaker: async_sessionmaker, client, order_id: uuid.UUID) -> str | None:
    """The order's service task, started for every track still needed (once per order: a
    compare-and-swap on ``task_id``)."""
    async with sessionmaker() as session:
        order = await session.get_one(DownloadOrder, order_id, populate_existing=True)
        if order.task_id:
            return order.task_id
        refs = [item.ref for item in await _open_items(session, order_id)]
        folder, quality = order.folder, order.quality
    if not refs:
        return None
    answer = await client.download(refs, quality, folder)
    task_id = str(answer.get("task_id") or "")
    if not task_id:
        raise SourceServiceError("invalid_answer", "no task_id")
    async with sessionmaker() as session, session.begin():
        taken = await session.execute(
            update(DownloadOrder)
            .where(
                DownloadOrder.id == order_id,
                DownloadOrder.task_id.is_(None),
                DownloadOrder.status == OrderStatus.DOWNLOADING,
            )
            .values(task_id=task_id)
        )
        if taken.rowcount:
            await order_changed(session, order_id)
            return task_id
    async with sessionmaker() as session, session.begin():
        # Cancelled while the service was asked: the clean-up has to stop this task too.
        kept = await session.execute(
            update(DownloadOrder)
            .where(
                DownloadOrder.id == order_id,
                DownloadOrder.task_id.is_(None),
                DownloadOrder.status != OrderStatus.DOWNLOADING,
            )
            .values(task_id=task_id, cleanup_pending=True)
        )
    if not kept.rowcount:  # the order has another task: this one is not needed
        with contextlib.suppress(SourceServiceError):
            await client.cancel_task(task_id)
    return None


async def _forget_task(sessionmaker: async_sessionmaker, order_id: uuid.UUID, task_id: str) -> None:
    async with sessionmaker() as session, session.begin():
        await session.execute(
            update(DownloadOrder)
            .where(
                DownloadOrder.id == order_id,
                DownloadOrder.task_id == task_id,
                DownloadOrder.status == OrderStatus.DOWNLOADING,
            )
            .values(task_id=None)
        )


# --- cancelling -------------------------------------------------------------------------------


async def job_cancelled(session: AsyncSession, job: Job) -> None:
    """A cancelled download job ends its order (``jobs.service.on_cancelled``); the clean-up
    follows after the commit."""
    order = await session.scalar(
        select(DownloadOrder).where(DownloadOrder.job_id == job.id).with_for_update()
    )
    if order is None or order.status != OrderStatus.DOWNLOADING:
        return
    for item in await _open_items(session, order.id):
        item.state, item.waiting_reason = OrderItemState.FAILED, None
        item.message = CANCELLED
        await item_changed(session, item.id)
    order.status, order.message = OrderStatus.FAILED, CANCELLED
    order.finished_at = utcnow()
    order.cleanup_pending = True
    await session.flush()
    await order_changed(session, order.id)
    if (bound := session.info.get(CLEAN_UP)) is None:
        return  # the next check of the service cleans up
    services, order_id = bound[1], order.id
    event.listen(
        session.sync_session,
        "after_commit",
        lambda _session: services.in_background(clean_up(*bound, order_id)),
        once=True,
    )


async def clean_up_pending(
    sessionmaker: async_sessionmaker,
    services: SourceServices,
    settings: Settings,
    url: str | None,
) -> None:
    """Clean up the cancelled orders of the service at ``url`` (None: of services that are no
    longer configured)."""
    of_service = (
        DownloadOrder.service_url == url
        if url is not None
        else DownloadOrder.service_url.not_in(services.urls)
    )
    async with sessionmaker() as session:
        order_ids = list(
            await session.scalars(
                select(DownloadOrder.id).where(DownloadOrder.cleanup_pending, of_service)
            )
        )
    for order_id in order_ids:
        await clean_up(sessionmaker, services, settings, order_id)


async def clean_up(
    sessionmaker: async_sessionmaker,
    services: SourceServices,
    settings: Settings,
    order_id: uuid.UUID,
) -> None:
    """After a cancel: stop the task, import every finished track, and delete what is left of
    the download once the service writes nothing any more. Repeated until it has succeeded."""
    async with services.cleanup_lock:
        try:
            async with sessionmaker() as session:
                order = await session.get_one(DownloadOrder, order_id)
            if not order.cleanup_pending:
                return
            task, finished = await _stop_task(services, order.service_url, order.task_id)
            await _record_names(sessionmaker, order_id, finished)
            # Still running (a service without cancel): the import waits for its tracks.
            if task == "running":
                return
            # Unreachable: what is known is imported now, the rest and the folder later.
            if not await _import_downloaded(sessionmaker, settings, order_id):
                return
            if task == "unreachable":
                return
            if not await asyncio.to_thread(_delete_folder, downloads_root(settings), order.id):
                return
            async with sessionmaker() as session, session.begin():
                await session.execute(
                    update(DownloadOrder)
                    .where(
                        DownloadOrder.id == order_id,
                        DownloadOrder.task_id.is_not_distinct_from(order.task_id),
                    )
                    .values(cleanup_pending=False)
                )
        except Exception:
            logger.exception("cleaning up cancelled order %s failed", order_id)


async def _stop_task(
    services: SourceServices, url: str, task_id: str | None
) -> tuple[Literal["stopped", "running", "unreachable"], dict[str, str]]:
    """Cancel the service task; says whether anything is still written for it, and which
    tracks it finished (ref -> file), read before and after the cancel."""
    finished: dict[str, str] = {}
    if task_id is None or url not in services.urls:
        return "stopped", finished
    client = services.client(url)
    try:
        finished |= _finished(await client.task(task_id))
    except SourceServiceError as error:
        if error.code == "unreachable":
            return "unreachable", finished
    cancelled = False
    try:
        await client.cancel_task(task_id)
        cancelled = True
    except SourceServiceError as error:  # also a service without cancelling
        logger.info("task %s at %s not cancelled: %s", task_id, url, error.code)
    try:
        task = await client.task(task_id)
    except SourceServiceError as error:
        if error.code == "not_found":
            return "stopped", finished
        if error.code == "unreachable":
            return "unreachable", finished
        return "stopped" if cancelled else "running", finished
    finished |= _finished(task)
    ended = cancelled or task.get("state") in ("done", "failed")
    return "stopped" if ended else "running", finished


async def _record_names(
    sessionmaker: async_sessionmaker, order_id: uuid.UUID, finished: dict[str, str]
) -> None:
    """Remember the files of tracks that were finished after the cancel had ended their items,
    so that they are still known if the service forgets the task."""
    if not finished:
        return
    async with sessionmaker() as session, session.begin():
        for ref, file in finished.items():
            await session.execute(
                update(DownloadOrderItem)
                .where(_cancelled_items(order_id), DownloadOrderItem.ref == ref)
                .values(file=file)
            )


def _cancelled_items(order_id: uuid.UUID) -> ColumnElement[bool]:
    return and_(
        DownloadOrderItem.order_id == order_id,
        DownloadOrderItem.state == OrderItemState.FAILED,
        DownloadOrderItem.message == CANCELLED,
    )


async def _import_downloaded(
    sessionmaker: async_sessionmaker, settings: Settings, order_id: uuid.UUID
) -> bool:
    """Import the finished tracks that are not in an import yet. The service may still be
    writing into the order's folder, so it is never imported as a whole: the files move into a
    folder beside it, which becomes the order's. False while an earlier import of the order is
    running: further tracks need another one, and that one waits."""
    async with sessionmaker() as session:
        order = await session.get_one(DownloadOrder, order_id)
        wanted = [and_(_cancelled_items(order_id), DownloadOrderItem.file.is_not(None))]
        if order.import_id is None:
            wanted.append(
                and_(
                    DownloadOrderItem.order_id == order_id,
                    DownloadOrderItem.state == OrderItemState.DOWNLOADED,
                )
            )
        items = list(
            await session.scalars(
                select(DownloadOrderItem).where(or_(*wanted)).order_by(DownloadOrderItem.position)
            )
        )
    if not items:
        return True
    if order.status == OrderStatus.IMPORTING:
        return False
    old = downloads_root(settings) / str(order.id)
    new = old.with_name(_import_folder_name(order))
    moved = await asyncio.to_thread(_move_files, old, new, [item.file or "" for item in items])
    for item in items:
        if item.file not in moved and item.state == OrderItemState.DOWNLOADED:
            await _refuse_file(sessionmaker, item.id)
    if not moved or order.created_by is None:
        return True
    folder, root = await asyncio.to_thread(
        import_paths.resolve_folder, str(new), settings.import_root_paths
    )
    modes = await asyncio.to_thread(import_paths.probe_modes, folder, settings.library_path)
    async with sessionmaker() as session, session.begin():
        # A write first, so that two processes do not both start the import.
        held = await session.execute(
            update(DownloadOrder)
            .where(
                DownloadOrder.id == order.id,
                DownloadOrder.import_id.is_not_distinct_from(order.import_id),
                DownloadOrder.status != OrderStatus.IMPORTING,
            )
            .values(cleanup_pending=True)
        )
        if not held.rowcount:
            return False
        # Only now: an import that ends marks every downloaded item as its own.
        changed = []
        for item in await session.scalars(
            select(DownloadOrderItem).where(
                DownloadOrderItem.id.in_([item.id for item in items if item.file in moved])
            )
        ):
            _downloaded(item, item.file or "")
            changed.append(item)
        await _items_changed(session, order.id, changed)
        current = await session.get_one(DownloadOrder, order.id)
        current.folder, current.finished_at = str(new), None
        current.message = CANCELLED
        await _import_folder(session, current, folder, root, modes)
    return True


def _import_folder_name(order: DownloadOrder) -> str:
    """``<order id>-cancelled``, and ``-cancelled-2`` … for tracks finished after an import."""
    first = f"{order.id}-cancelled"
    if order.import_id is None:
        return first
    number = Path(order.folder).name.removeprefix(first).removeprefix("-")
    return f"{first}-{int(number or 1) + 1}"


def _move_files(old: Path, new: Path, files: list[str]) -> set[str]:
    """Move the files (relative to ``old``, as the service named them) to ``new``; returns
    those now there. A name that leads out of the folder, and symbolic links, are left alone."""
    moved: set[str] = set()
    if old.parent.is_symlink() or old.is_symlink() or new.is_symlink():
        return moved
    for name in files:
        if not name or Path(name).is_absolute() or ".." in Path(name).parts:
            continue
        source, target = old / name, new / name
        if target.is_file() and not target.is_symlink():  # moved before a crash
            moved.add(name)
            continue
        if source.is_symlink() or not source.is_file():
            continue
        if not source.resolve().is_relative_to(old.resolve()):
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        source.rename(target)
        moved.add(name)
    return moved


def _delete_folder(downloads: Path, order_id: uuid.UUID) -> bool:
    """Delete ``<downloads>/<order id>`` without following symbolic links; False if it could
    not be deleted and has to be tried again."""
    folder = downloads / str(order_id)
    if downloads.is_symlink() or folder.is_symlink():
        logger.warning("%s is reached through a symbolic link: not deleted", folder)
        return True
    try:
        shutil.rmtree(folder)
    except FileNotFoundError:
        pass
    except OSError as error:
        logger.warning("%s not deleted: %s", folder, error)
        return False
    return True


async def _refuse_file(sessionmaker: async_sessionmaker, item_id: uuid.UUID) -> None:
    async with sessionmaker() as session, session.begin():
        item = await session.get_one(DownloadOrderItem, item_id)
        item.state, item.outcome = OrderItemState.FAILED, ItemOutcome.FAILED
        item.message = "not imported"
        await session.flush()
        await item_changed(session, item.id)
        await order_changed(session, item.order_id)


# --- into the library -------------------------------------------------------------------------


async def finish_downloads(
    sessionmaker: async_sessionmaker, settings: Settings, order_id: uuid.UUID
) -> None:
    """After the last item: import the downloaded files, or finish the order without any."""
    async with sessionmaker() as session:
        downloaded = await session.scalar(
            select(func.count()).where(
                DownloadOrderItem.order_id == order_id,
                DownloadOrderItem.state == OrderItemState.DOWNLOADED,
            )
        )
        order = await session.get_one(DownloadOrder, order_id)
        if order.status != OrderStatus.DOWNLOADING:
            return
        folder, created_by = Path(order.folder), order.created_by
    if not downloaded or created_by is None:
        async with sessionmaker() as session, session.begin():
            if (order := await _downloading(session, order_id)) is None:
                return
            order.status = OrderStatus.DONE if downloaded == 0 else OrderStatus.FAILED
            order.finished_at = utcnow()
            await order_changed(session, order.id)
        return
    try:
        resolved, root = await asyncio.to_thread(
            import_paths.resolve_folder, str(folder), settings.import_root_paths
        )
        modes = await asyncio.to_thread(import_paths.probe_modes, resolved, settings.library_path)
    except (import_paths.PathRefused, OSError) as error:
        async with sessionmaker() as session, session.begin():
            if (order := await _downloading(session, order_id)) is None:
                return
            order.status, order.message = OrderStatus.FAILED, f"import: {error}"[:500]
            order.finished_at = utcnow()
            await order_changed(session, order.id)
        return
    async with sessionmaker() as session, session.begin():
        if (order := await _downloading(session, order_id)) is None:
            return
        await _import_folder(session, order, resolved, root, modes)


async def _import_folder(
    session: AsyncSession,
    order: DownloadOrder,
    folder: Path,
    root: Path,
    modes: import_paths.Modes,
) -> None:
    library_import = await imports.start(
        session,
        folder=folder,
        root=root,
        mode=ImportMode.MOVE,
        same_mount=modes.same_mount,
        allow_tag_writes=False,
        created_by=order.created_by,
        confirm_automatically=True,
    )
    order.import_id = library_import.id
    order.status = OrderStatus.IMPORTING
    await order_changed(session, order.id)


async def import_ended(session: AsyncSession, library_import: LibraryImport) -> None:
    """When the import of an order ends: outcomes per item, the source of every new original,
    and the discarded files removed (registered with ``library_import.service.on_finished``)."""
    order = await session.scalar(
        select(DownloadOrder).where(DownloadOrder.import_id == library_import.id).with_for_update()
    )
    if order is None:
        return
    folder = Path(order.folder)
    results = {
        _relative(row.path, folder): row
        for row in await session.scalars(
            select(ImportItem).where(ImportItem.import_id == library_import.id)
        )
    }
    retrieved = utcnow()
    discarded: list[Path] = []
    for item in await session.scalars(
        select(DownloadOrderItem).where(
            DownloadOrderItem.order_id == order.id,
            DownloadOrderItem.state == OrderItemState.DOWNLOADED,
        )
    ):
        row = results.get(item.file or "")
        outcome = OUTCOMES.get(row.result) if row is not None and row.result else None
        item.outcome = outcome or ItemOutcome.FAILED
        item.state = (
            OrderItemState.FAILED if item.outcome == ItemOutcome.FAILED else OrderItemState.DONE
        )
        if row is None:
            item.message = "not imported"
        elif row.result in DISCARDED:
            discarded.append(folder / (item.file or ""))
        if (
            row is not None
            and row.audio_file_id
            and item.outcome
            in (
                ItemOutcome.NEW,
                ItemOutcome.REPLACED,
            )
        ):
            await _with_source(session, order, item, row.audio_file_id, retrieved)
        await item_changed(session, item.id)
        await _job_item_outcome(session, order.job_id, item.position, item.outcome)
    done = library_import.status.value == "done"
    order.status = OrderStatus.DONE if done else OrderStatus.FAILED
    if not done:
        order.message = library_import.error or library_import.status.value
    order.finished_at = utcnow()
    await order_changed(session, order.id)
    # The discarded files are copies of what the library already has; a crash before the
    # commit leaves them for the next attempt.
    await asyncio.to_thread(_remove_files, discarded, folder)


def _relative(path: str, folder: Path) -> str:
    with contextlib.suppress(ValueError):
        return str(Path(path).relative_to(folder))
    return path


async def _with_source(
    session: AsyncSession,
    order: DownloadOrder,
    item: DownloadOrderItem,
    audio_file_id: uuid.UUID,
    retrieved: datetime,
) -> None:
    source = Source(
        kind=order.source,
        label=order.service_name,
        short=order.short,
        external_id=item.ref,
        url=order.url,
        retrieved_at=retrieved,
    )
    session.add(source)
    await session.flush()
    await session.execute(
        update(AudioFile).where(AudioFile.id == audio_file_id).values(source_id=source.id)
    )
    await record_change(
        session,
        entity_type="audio_file",
        entity_id=audio_file_id,
        operation=ChangeOperation.UPDATE,
        scope=ChangeScope.SHARED,
    )
    # The track rows show the source.
    recording_id = select(AudioFile.recording_id).where(AudioFile.id == audio_file_id)
    tracks = await session.scalars(
        select(Track.id).where(Track.recording_id.in_(recording_id.scalar_subquery()))
    )
    await record_changes(
        session,
        entity_type="track",
        entity_ids=list(tracks),
        operation=ChangeOperation.UPDATE,
        scope=ChangeScope.SHARED,
    )


async def _job_item_outcome(
    session: AsyncSession, job_id: uuid.UUID | None, position: int, outcome: ItemOutcome
) -> None:
    if job_id is None:
        return
    job_item = await session.scalar(
        select(JobItem).where(JobItem.job_id == job_id, JobItem.position == position)
    )
    if job_item is not None:
        job_item.outcome = outcome
        await session.flush()
        await jobs.record_item_change(session, job_item.id)


def _remove_files(files: list[Path], folder: Path) -> None:
    for path in files:
        with contextlib.suppress(FileNotFoundError):
            if folder in path.parents:
                path.unlink()
    # The folder goes once nothing is left (files waiting for a review decision stay).
    with contextlib.suppress(OSError):
        if folder.is_dir() and not any(folder.rglob("*")):
            shutil.rmtree(folder)


def item_summary(items: list[Any]) -> dict[str, int]:
    """Counts of an order's items for the orders list (spec: mockup Main)."""
    counts = {"total": 0, "done": 0, "running": 0, "waiting": 0, "failed": 0}
    for state in items:
        counts["total"] += 1
        if state in (OrderItemState.DONE, OrderItemState.SKIPPED, OrderItemState.DOWNLOADED):
            counts["done"] += 1
        elif state == OrderItemState.RUNNING:
            counts["running"] += 1
        elif state == OrderItemState.FAILED:
            counts["failed"] += 1
        else:
            counts["waiting"] += 1
    return counts


imports.on_finished(import_ended)
jobs.on_cancelled(JOB_TYPE, job_cancelled)
