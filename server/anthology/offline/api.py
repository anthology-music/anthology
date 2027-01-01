"""REST routes of offline content (spec: offline): marking, the tracks of a mark and preparing
their files. The marks themselves come from the stream ``offline.marks``."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from anthology.api.deps import CurrentSession, DownloadSession
from anthology.core.media_urls import DOWNLOADS_PATH, ticket
from anthology.covers import service as covers
from anthology.db import get_session
from anthology.offline import service
from anthology.offline.models import MarkTarget
from anthology.offline.schemas import (
    MAX_PAGE,
    DownloadsIn,
    DownloadsOut,
    DownloadTicket,
    FilesIn,
    OfflineFile,
    OfflineTracks,
)
from anthology.playback import delivery
from anthology.users.service import SessionInfo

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


def _deliverer(request: Request) -> delivery.Deliverer:
    state = request.app.state
    return delivery.Deliverer(
        request.app.url_path_for,
        state.media_signer.sign,
        state.transcoder,
        state.settings.media_url_client_ttl_seconds,
    )


@router.post("/files")
async def files(
    request: Request, session: Session, current: CurrentSession, body: FilesIn
) -> list[OfflineFile]:
    """The files of up to three tracks: a signed address, or that they are being prepared."""
    ids = [_uuid(v) for v in body.track_ids]
    return await service.files(session, current, _deliverer(request), ids)


def _ticket(request: Request, current: SessionInfo) -> str:
    return ticket(
        request.app.state.media_signer,
        DOWNLOADS_PATH,
        current.user_id,
        current.user_device_id,
        request.app.state.settings.media_key_overlap_seconds,
    )


@router.post("/ticket")
async def download_ticket(request: Request, current: CurrentSession) -> DownloadTicket:
    """The access of the Android app's downloads (spec: offline, Access of the downloads)."""
    return DownloadTicket(ticket=_ticket(request, current))


@router.post(DOWNLOADS_PATH.removeprefix("/api/v1/offline"))
async def downloads(
    request: Request, session: Session, device: DownloadSession, body: DownloadsIn
) -> DownloadsOut:
    """The one request of the Android app's downloads: the files of up to three tracks, as
    ``/offline/files`` answers, a grant for the images and the next ticket."""
    ids = [_uuid(v) for v in body.track_ids]
    found = await service.files(session, device, _deliverer(request), ids) if ids else []
    return DownloadsOut(
        files=found,
        images=covers.image_grant(
            request.app.state.media_signer, device.user_id, device.user_device_id
        ),
        ticket=_ticket(request, device),
    )
