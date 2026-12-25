"""Uploading, previewing and importing a catalogue file, and what follows an import (spec:
publishers, Catalogue import, After a catalogue import; design of change
publisher-catalogue-import).

Every run of an import writes a new generation of products; the switch makes it visible in one
transaction, and only if it is still this run's. Nothing of a file is logged and no job message
contains any of it: messages of exceptions may quote cells.
"""

import asyncio
import json
import logging
import time
import uuid
from collections.abc import AsyncIterable, Iterator
from datetime import timedelta
from itertools import islice
from pathlib import Path

from sqlalchemy import delete, insert, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from anthology.core.changes import record_audit
from anthology.jobs import service as jobs
from anthology.jobs.handlers import ItemContext, ItemResult
from anthology.jobs.models import Job, JobStatus, PriorityClass
from anthology.publishers import catalogue, columns, editions, searching, service, spreadsheet
from anthology.publishers.adapters.base import ConfigError
from anthology.publishers.models import (
    CatalogueProduct,
    LinkState,
    Publication,
    PublicationWork,
    Publisher,
    PublisherCatalogue,
    PublisherSearch,
)
from anthology.publishers.schemas import (
    CatalogueImportIn,
    CatalogueOut,
    CataloguePreviewOut,
    CatalogueReport,
)
from anthology.publishers.service import PublisherAccess, PublisherServiceError
from anthology.publishers.spreadsheet import FileError
from anthology.review import service as review

logger = logging.getLogger(__name__)

IMPORT_JOB = "publisher_catalogue_import"
UPLOAD_AGE = timedelta(days=1)
BATCH = 1_000
PREVIEW_ROWS = 20
# The row numbers a report keeps for each reason.
REPORTED_ROWS = 20
MAX_FILE_NAME = 255
MAX_CELL = 500
LIMITS = {
    "file_too_large": spreadsheet.MAX_BYTES,
    "unpacked_too_large": spreadsheet.MAX_UNPACKED,
    "too_many_rows": spreadsheet.MAX_ROWS,
    "too_many_columns": spreadsheet.MAX_COLUMNS,
}


async def catalogue_publisher(
    session: AsyncSession,
    access: PublisherAccess,
    publisher_id: uuid.UUID,
    *,
    lock: bool = False,
) -> Publisher:
    """The publisher, whose adapter has to read a catalogue file."""
    publisher = await service.get(session, publisher_id, lock=lock)
    if not access.reads_catalogue(publisher.adapter_type):
        raise PublisherServiceError("no_catalogue_adapter")
    return publisher


# --- uploads ----------------------------------------------------------------------------------


def _path(access: PublisherAccess, publisher_id: uuid.UUID, upload: str) -> Path:
    """The staged file of an upload of this publisher."""
    try:
        upload_id = uuid.UUID(upload)
    except ValueError as error:
        raise PublisherServiceError("upload_missing") from error
    return access.uploads / f"{publisher_id.hex}-{upload_id.hex}"


def _name_path(path: Path) -> Path:
    return path.with_name(path.name + ".name")


def _file_name(value: str) -> str:
    """The name without folders and control characters."""
    name = value.replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(c for c in name if c.isprintable()).strip()
    return name[:MAX_FILE_NAME] or "catalogue"


def _remove(path: Path) -> None:
    path.unlink(missing_ok=True)
    _name_path(path).unlink(missing_ok=True)


def _read_name(path: Path) -> str:
    return _name_path(path).read_text(encoding="utf-8")


async def receive(
    access: PublisherAccess, publisher_id: uuid.UUID, name: str, chunks: AsyncIterable[bytes]
) -> tuple[str, str]:
    """Stage an uploaded file and check what can be checked at once: its kind and its
    sizes. Returns the ID of the upload and the file's name."""
    await cleanup_uploads(access)
    upload = uuid.uuid4().hex
    path = _path(access, publisher_id, upload)
    name = _file_name(name)
    await asyncio.to_thread(access.uploads.mkdir, parents=True, exist_ok=True)
    try:
        size = 0
        stream = await asyncio.to_thread(path.open, "wb")
        try:
            async for chunk in chunks:
                size += len(chunk)
                if size > spreadsheet.MAX_BYTES:
                    raise FileError("file_too_large", spreadsheet.MAX_BYTES)
                await asyncio.to_thread(stream.write, chunk)
        finally:
            await asyncio.to_thread(stream.close)
        await asyncio.to_thread(spreadsheet.inspect, path)
        await asyncio.to_thread(_name_path(path).write_text, name, encoding="utf-8")
    except BaseException:
        await asyncio.to_thread(_remove, path)
        raise
    return upload, name


async def cleanup_uploads(access: PublisherAccess) -> None:
    """Delete uploads older than a day, except those of a publisher whose import is not
    finished."""

    def old() -> dict[str, list[Path]]:
        limit = time.time() - UPLOAD_AGE.total_seconds()
        found: dict[str, list[Path]] = {}
        for path in access.uploads.glob("*-*"):
            try:
                if path.stat().st_mtime < limit:
                    found.setdefault(path.name.split("-", 1)[0], []).append(path)
            except FileNotFoundError:
                continue
        return found

    found = await asyncio.to_thread(old)
    if not found:
        return
    async with access.sessionmaker() as session:
        running = await session.execute(
            select(PublisherCatalogue.publisher_id, PublisherCatalogue.job_id).where(
                PublisherCatalogue.publisher_id.in_([uuid.UUID(value) for value in found]),
                PublisherCatalogue.job_id.is_not(None),
            )
        )
        for publisher_id, job_id in running.all():
            if await jobs.is_unfinished(session, job_id):
                found.pop(publisher_id.hex, None)

    def remove() -> None:
        for paths in found.values():
            for path in paths:
                path.unlink(missing_ok=True)

    await asyncio.to_thread(remove)


# --- preview and start ------------------------------------------------------------------------


def _first_rows(path: Path, sheet: str | None, remembered: str | None):
    """The sheets, the chosen one and its first rows; without a choice the sheet of the last
    import, else the first."""
    try:
        with spreadsheet.open_table(path, sheet or remembered) as table:
            rows = [cells for _number, cells in islice(table.rows, PREVIEW_ROWS)]
            return table.sheets, table.sheet, rows
    except FileError as error:
        if error.code != "unknown_sheet" or sheet is not None:
            raise
    return _first_rows(path, None, None)


async def preview(
    access: PublisherAccess,
    publisher_id: uuid.UUID,
    upload: str,
    sheet: str | None,
    heading_row: int | None,
) -> CataloguePreviewOut:
    path = _path(access, publisher_id, upload)
    async with access.sessionmaker() as session:
        await catalogue_publisher(session, access, publisher_id)
        row = await session.get(PublisherCatalogue, publisher_id)
    last = json.loads(row.columns_json) if row and row.columns_json else {}
    try:
        name = await asyncio.to_thread(_read_name, path)
        sheets, chosen, rows = await asyncio.to_thread(_first_rows, path, sheet, last.get("sheet"))
    except FileNotFoundError as error:
        raise PublisherServiceError("upload_missing") from error
    number, assigned = columns.suggest(
        rows,
        heading_row=heading_row,
        stored=last.get("fields"),
        stored_row=last.get("heading_row"),
    )
    width = max((len(cells) for cells in rows), default=0)
    return CataloguePreviewOut(
        file_name=name,
        sheets=sheets,
        sheet=chosen,
        rows=[
            [spreadsheet.display(value)[:MAX_CELL] for value in cells] + [""] * (width - len(cells))
            for cells in rows
        ],
        heading_row=number,
        columns=assigned,
    )


async def start_import(
    session: AsyncSession,
    access: PublisherAccess,
    publisher_id: uuid.UUID,
    data: CatalogueImportIn,
    user_id: uuid.UUID,
) -> uuid.UUID:
    publisher = await catalogue_publisher(session, access, publisher_id, lock=True)
    if "title" not in data.columns:
        raise ConfigError("columns", "title_required")
    path = _path(access, publisher_id, data.upload)
    try:
        name = await asyncio.to_thread(_read_name, path)
    except FileNotFoundError as error:
        raise PublisherServiceError("upload_missing") from error
    # A write first: two processes cannot start two (SQLite has no row locks).
    upsert = pg_insert if session.bind.dialect.name == "postgresql" else sqlite_insert
    await session.execute(
        upsert(PublisherCatalogue)
        .values(publisher_id=publisher_id, products=0)
        .on_conflict_do_nothing(index_elements=["publisher_id"])
    )
    row = await session.get(
        PublisherCatalogue, publisher_id, with_for_update=True, populate_existing=True
    )
    if row.job_id is not None and await jobs.is_unfinished(session, row.job_id):
        raise PublisherServiceError("import_running")
    job = await jobs.create_job(
        session,
        type_=IMPORT_JOB,
        title=f"Catalogue import: {publisher.name}"[:256],
        items=[publisher.name],
        created_by=user_id,
        params={
            "publisher_id": str(publisher_id),
            "upload": data.upload,
            "sheet": data.sheet,
            "heading_row": data.heading_row,
            "columns": data.columns,
            "file_name": name,
        },
        priority_class=PriorityClass.INTERACTIVE,
    )
    row.job_id = job.id
    row.code = None
    await service.changed(session, publisher_id)
    await record_audit(
        session,
        entity_type=service.ENTITY,
        entity_id=publisher_id,
        action="catalogue_import",
        user_id=user_id,
        diff={"file": name},
    )
    return job.id


async def state(
    session: AsyncSession, access: PublisherAccess, publisher_id: uuid.UUID
) -> CatalogueOut:
    await service.get(session, publisher_id)
    row = await session.get(PublisherCatalogue, publisher_id, populate_existing=True)
    if row is None:
        return CatalogueOut(
            file_name=None,
            products=0,
            imported_at=None,
            report=None,
            code=None,
            limit=None,
            job_id=None,
        )
    running = row.job_id is not None and await jobs.is_unfinished(session, row.job_id)
    return CatalogueOut(
        file_name=row.file_name,
        products=row.products,
        imported_at=row.imported_at,
        report=CatalogueReport(**json.loads(row.report_json)) if row.report_json else None,
        code=row.code,
        limit=LIMITS.get(row.code),
        job_id=str(row.job_id) if running else None,
    )


# --- the import -------------------------------------------------------------------------------


class _Reading:
    """The products of a file in batches of rows to insert, and what was left out. Used from
    one thread at a time."""

    def __init__(
        self, path: Path, publisher_id: uuid.UUID, generation: uuid.UUID, params: dict
    ) -> None:
        self._path = path
        self._publisher_id = publisher_id
        self._generation = generation
        self._sheet = params["sheet"]
        self._heading_row = params["heading_row"]
        self._columns = params["columns"]
        self.header: list = []
        self.sheet: str | None = None
        self.products = 0
        self.left_out = {
            "no_title": {"count": 0, "rows": []},
            "duplicate": {"count": 0, "rows": []},
        }

    def _leave_out(self, reason: str, number: int) -> None:
        entry = self.left_out[reason]
        entry["count"] += 1
        if len(entry["rows"]) < REPORTED_ROWS:
            entry["rows"].append(number)

    def batches(self) -> Iterator[list[dict]]:
        seen: set[str] = set()
        batch: list[dict] = []
        with spreadsheet.open_table(self._path, self._sheet, self._heading_row) as table:
            self.sheet = table.sheet
            for number, cells in table.rows:
                if number == self._heading_row:
                    self.header = cells
                if number <= self._heading_row or not cells:
                    continue
                hit = columns.convert(cells, self._columns)
                if hit is None:
                    self._leave_out("no_title", number)
                elif hit.key in seen:
                    self._leave_out("duplicate", number)
                else:
                    seen.add(hit.key)
                    self.products += 1
                    batch.append(
                        catalogue.product_row(self._publisher_id, self._generation, number, hit)
                    )
                    if len(batch) == BATCH:
                        yield batch
                        batch = []
        if batch:
            yield batch


async def run(access: PublisherAccess, ctx: ItemContext) -> ItemResult:
    """The one item of an import job; safe to run again."""
    publisher_id = uuid.UUID(ctx.params["publisher_id"])
    try:
        return await _run(access, ctx, publisher_id)
    except FileError as error:
        code = error.code
    except FileNotFoundError:
        code = "upload_missing"
    except IntegrityError:  # the publisher was deleted
        await access.forget(publisher_id)
        return ItemResult(message="deleted")
    except Exception as error:
        # Neither the message nor the traceback: they may contain contents of cells.
        logger.warning("catalogue import failed: %s", type(error).__name__)
        code = "error"
    try:
        return await _failed(access, ctx, publisher_id, code)
    except Exception as error:
        logger.warning("catalogue import not stored: %s", type(error).__name__)
        return ItemResult(message="error", failed=True)


def _switched(row: PublisherCatalogue, job_id: uuid.UUID) -> bool:
    return bool(row.report_json) and json.loads(row.report_json).get("job") == str(job_id)


async def _run(access: PublisherAccess, ctx: ItemContext, publisher_id: uuid.UUID) -> ItemResult:
    path = _path(access, publisher_id, ctx.params["upload"])
    generation = uuid.uuid4()
    async with access.sessionmaker() as session, session.begin():
        publisher = await session.get(Publisher, publisher_id)
        row = await session.get(PublisherCatalogue, publisher_id)
        if publisher is None or row is None:
            await asyncio.to_thread(_remove, path)
            return ItemResult(message="deleted")
        done = _switched(row, ctx.job_id)
        if not done:
            claimed = await session.execute(
                update(PublisherCatalogue)
                .where(
                    PublisherCatalogue.publisher_id == publisher_id,
                    PublisherCatalogue.job_id == ctx.job_id,
                )
                .values(pending_generation=generation)
            )
            if not claimed.rowcount:
                return ItemResult(message="superseded")
    if done:
        await _clean_up(access, publisher_id, path)
        return ItemResult(message="done")
    if not access.reads_catalogue(publisher.adapter_type):
        return await _failed(access, ctx, publisher_id, "no_catalogue_adapter")

    reading = _Reading(path, publisher_id, generation, ctx.params)
    batches = reading.batches()
    try:
        while (batch := await asyncio.to_thread(next, batches, None)) is not None:
            if await ctx.cancelled():
                return await _abandon(access, ctx, publisher_id, generation, path)
            async with access.sessionmaker() as session, session.begin():
                await session.execute(insert(CatalogueProduct), batch)
            await ctx.report(min(reading.products / spreadsheet.MAX_ROWS, 0.9))
    finally:
        # A cancelled task may leave the thread reading; it is closed with the generator then.
        if not batches.gi_running:
            batches.close()
    if not reading.products:
        return await _failed(access, ctx, publisher_id, "no_products")
    if await ctx.cancelled():
        return await _abandon(access, ctx, publisher_id, generation, path)

    for attempt in range(3):
        try:
            reason = await _switch(access, ctx, publisher_id, generation, reading)
            break
        except IntegrityError:
            # A work was deleted while it was noted for the next search: once more.
            async with access.sessionmaker() as session:
                if attempt == 2 or await session.get(Publisher, publisher_id) is None:
                    raise
    if reason == "no_catalogue_adapter":
        return await _failed(access, ctx, publisher_id, reason)
    if reason is not None:
        return await _abandon(access, ctx, publisher_id, generation, path)
    await _clean_up(access, publisher_id, path)
    return ItemResult(message="done")


async def _switch(
    access: PublisherAccess,
    ctx: ItemContext,
    publisher_id: uuid.UUID,
    generation: uuid.UUID,
    reading: _Reading,
) -> str | None:
    """Make the generation visible and do what follows an import, in one transaction (design:
    The import job; lock order: publisher, own job, catalogue row). Returns why not."""
    async with access.sessionmaker() as session, session.begin():
        publisher = await session.get(
            Publisher, publisher_id, with_for_update=True, populate_existing=True
        )
        job = await jobs.lock_job(session, ctx.job_id)
        row = await session.get(
            PublisherCatalogue, publisher_id, with_for_update=True, populate_existing=True
        )
        if (
            publisher is None
            or row is None
            or job is None
            or job.status == JobStatus.CANCELLED
            or row.job_id != ctx.job_id
            or row.pending_generation != generation
        ):
            return "superseded"
        if not access.reads_catalogue(publisher.adapter_type):
            return "no_catalogue_adapter"

        fields = columns.to_stored(reading.header, ctx.params["columns"])
        previous = json.loads(row.columns_json)["fields"] if row.columns_json else None
        # Only if it is still this run's (a cancellation clears the pending generation).
        switched = await session.execute(
            update(PublisherCatalogue)
            .where(
                PublisherCatalogue.publisher_id == publisher_id,
                PublisherCatalogue.pending_generation == generation,
                PublisherCatalogue.job_id == ctx.job_id,
            )
            .values(
                generation=generation,
                pending_generation=None,
                code=None,
                file_name=ctx.params["file_name"],
                columns_json=json.dumps(
                    {
                        "sheet": reading.sheet,
                        "heading_row": ctx.params["heading_row"],
                        "fields": fields,
                    }
                ),
                report_json=json.dumps(
                    {"rows": reading.products, **reading.left_out, "job": str(ctx.job_id)}
                ),
                products=reading.products,
                imported_at=access.clock(),
                imported_by=job.created_by,
            )
        )
        if not switched.rowcount:
            return "superseded"
        await _follow(session, access, publisher, previous not in (None, fields), job)
    return None


async def _follow(
    session: AsyncSession,
    access: PublisherAccess,
    publisher: Publisher,
    other_assignment: bool,
    job: Job,
) -> None:
    """What follows an import (design: After an import): suggestions are closed, the works
    concerned are due again, another assignment needs a new test, and an active publisher is
    searched."""
    source = publisher.id.hex
    now = access.clock()
    # The entries are locked before the works (lock order), and closed after them: their
    # counters come last.
    suggested = await review.lock_source(session, editions.TYPE, source)
    linked = await session.scalars(
        select(PublicationWork.work_id)
        .join(Publication, Publication.id == PublicationWork.publication_id)
        .where(Publication.publisher_id == publisher.id, PublicationWork.state == LinkState.LINKED)
        .distinct()
    )
    concerned = sorted({uuid.UUID(value) for value in suggested} | set(linked))
    await session.execute(
        update(PublisherSearch)
        .where(PublisherSearch.publisher_id == publisher.id)
        .values(next_at=now)
    )
    upsert = pg_insert if session.bind.dialect.name == "postgresql" else sqlite_insert
    for start in range(0, len(concerned), BATCH):
        statement = upsert(PublisherSearch).values(
            [
                {"publisher_id": publisher.id, "work_id": work_id, "repeat": True, "next_at": now}
                for work_id in concerned[start : start + BATCH]
            ]
        )
        await session.execute(
            statement.on_conflict_do_update(
                index_elements=["publisher_id", "work_id"], set_={"repeat": True, "next_at": now}
            )
        )
    await review.close_source(session, editions.TYPE, source, "source_changed")
    if other_assignment:
        publisher.config_version += 1
        publisher.active = False
        await session.flush()
    elif publisher.active:
        await searching.start_file_search(session, access, publisher, job.created_by)
    await service.changed(session, publisher.id)
    await record_audit(
        session,
        entity_type=service.ENTITY,
        entity_id=publisher.id,
        action="catalogue_imported",
        user_id=job.created_by,
        diff={"deactivated": True} if other_assignment else {},
    )


async def purge(access: PublisherAccess, publisher_id: uuid.UUID) -> None:
    """Delete the products that belong neither to the visible generation nor to a pending one;
    compared in the deleting statement, so that a new import keeps its rows."""
    kept = (
        select(PublisherCatalogue.publisher_id)
        .where(
            PublisherCatalogue.publisher_id == CatalogueProduct.publisher_id,
            or_(
                PublisherCatalogue.generation == CatalogueProduct.generation,
                PublisherCatalogue.pending_generation == CatalogueProduct.generation,
            ),
        )
        .exists()
    )
    async with access.sessionmaker() as session, session.begin():
        await session.execute(
            delete(CatalogueProduct)
            .where(CatalogueProduct.publisher_id == publisher_id, ~kept)
            .execution_options(synchronize_session=False)
        )


async def _clean_up(access: PublisherAccess, publisher_id: uuid.UUID, path: Path) -> None:
    """After an import: the file and the products of other generations."""
    await asyncio.to_thread(_remove, path)
    try:
        await purge(access, publisher_id)
        await cleanup_uploads(access)
    except Exception as error:  # the import is done; the next one cleans up
        logger.warning("clean-up of a catalogue failed: %s", type(error).__name__)


async def _abandon(
    access: PublisherAccess,
    ctx: ItemContext,
    publisher_id: uuid.UUID,
    generation: uuid.UUID,
    path: Path,
) -> ItemResult:
    """A run that was cancelled, paused or has lost its lease removes what it wrote; the file
    stays for a run that follows."""
    async with access.sessionmaker() as session, session.begin():
        await session.execute(
            update(PublisherCatalogue)
            .where(
                PublisherCatalogue.publisher_id == publisher_id,
                PublisherCatalogue.pending_generation == generation,
            )
            .values(pending_generation=None)
        )
        status = await session.scalar(select(Job.status).where(Job.id == ctx.job_id))
    await purge(access, publisher_id)
    if status in (None, JobStatus.CANCELLED):
        await asyncio.to_thread(_remove, path)
    return ItemResult(message="stopped")


async def _failed(
    access: PublisherAccess, ctx: ItemContext, publisher_id: uuid.UUID, code: str
) -> ItemResult:
    """The reason is stored with the publisher; the previous catalogue stays."""
    async with access.sessionmaker() as session, session.begin():
        result = await session.execute(
            update(PublisherCatalogue)
            .where(
                PublisherCatalogue.publisher_id == publisher_id,
                PublisherCatalogue.job_id == ctx.job_id,
            )
            .values(code=code, pending_generation=None)
        )
        if result.rowcount:
            await service.changed(session, publisher_id)
    await _clean_up(access, publisher_id, _path(access, publisher_id, ctx.params["upload"]))
    return ItemResult(message=code, failed=True)


async def cancelled(session: AsyncSession, job: Job) -> None:
    """A cancelled import leaves the previous catalogue and says so."""
    row = await session.scalar(
        select(PublisherCatalogue)
        .where(PublisherCatalogue.job_id == job.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None or _switched(row, job.id):
        return
    row.code = "cancelled"
    row.pending_generation = None
    await session.flush()
    await service.changed(session, row.publisher_id)
