"""REST routes of offline content (spec: offline): marking, the tracks of a mark and preparing
their files. The marks themselves come from the stream ``offline.marks``."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from anthology.api.deps import CurrentSession
from anthology.db import get_session
from anthology.offline import service
from anthology.offline.models import MarkTarget
from anthology.offline.schemas import MAX_PAGE, FilesIn, OfflineFile, OfflineTracks
from anthology.playback import delivery

router = APIRouter(prefix="/offline", tags=["offline"])

Session = Annotated[AsyncSession, Depends(get_session)]


def _uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="invalid_id") from error


def _failed(error: Exception) -> HTTPException:
    if isinstance(error, service.NotAnApp):
        return HTTPException(status.HTTP_403_FORBIDDEN, detail="not_an_app")
    if isinstance(error, service.InvalidCursor):
        return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="invalid_cursor")
    return HTTPException(status.HTTP_404_NOT_FOUND, detail="unknown_target")


@router.put("/marks/{target_type}/{target_id}", status_code=status.HTTP_204_NO_CONTENT)
async def add_mark(
    session: Session, current: CurrentSession, target_type: MarkTarget, target_id: str
) -> None:
    """Mark an album or playlist for offline use on this device."""
    try:
        await service.mark(session, current, target_type, _uuid(target_id))
    except (service.NotAnApp, service.UnknownTarget) as error:
        raise _failed(error) from error
    await session.commit()


@router.delete("/marks/{target_type}/{target_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_mark(
    session: Session, current: CurrentSession, target_type: MarkTarget, target_id: str
) -> None:
    try:
        await service.unmark(session, current, target_type, _uuid(target_id))
    except (service.NotAnApp, service.UnknownTarget) as error:
        raise _failed(error) from error
    await session.commit()


@router.get("/marks/{target_type}/{target_id}/tracks")
async def mark_tracks(
    session: Session,
    current: CurrentSession,
    target_type: MarkTarget,
    target_id: str,
    after: str | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE)] = MAX_PAGE,
    known: str | None = None,
) -> OfflineTracks:
    """The tracks of a mark in the order of the album or playlist, ``after`` the ``next_after``
    of the page before; without rows if the page still has the version ``known``."""
    try:
        return await service.tracks(
            session, current, target_type, _uuid(target_id), after=after, limit=limit, known=known
        )
    except (service.UnknownTarget, service.InvalidCursor) as error:
        raise _failed(error) from error


@router.post("/files")
async def files(
    request: Request, session: Session, current: CurrentSession, body: FilesIn
) -> list[OfflineFile]:
    """The files of up to three tracks: a signed address, or that they are being prepared."""
    state = request.app.state
    deliverer = delivery.Deliverer(
        request.app.url_path_for,
        state.media_signer.sign,
        state.transcoder,
        state.settings.media_url_client_ttl_seconds,
    )
    return await service.files(session, current, deliverer, [_uuid(v) for v in body.track_ids])
