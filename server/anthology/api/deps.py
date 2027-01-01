"""Request dependencies: authenticated session, roles and signed media URLs."""

from collections.abc import Awaitable, Callable
from typing import Annotated
from urllib.parse import parse_qsl

from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from anthology.core.media_urls import (
    DOWNLOADS_PATH,
    IMAGE_PREFIX,
    PLAYER_PATH,
    InvalidMediaUrlError,
    MediaGrant,
)
from anthology.core.security import InvalidTokenError, decode_access_token
from anthology.users.models import Role
from anthology.users.service import SessionInfo

_bearer = HTTPBearer(auto_error=False)

UNAUTHORIZED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="not_authenticated",
    headers={"WWW-Authenticate": "Bearer"},
)


async def current_session(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> SessionInfo:
    if credentials is None:
        raise UNAUTHORIZED
    try:
        claims = decode_access_token(request.app.state.token_key, credentials.credentials)
    except InvalidTokenError as error:
        raise UNAUTHORIZED from error
    info = await request.app.state.session_cache.authenticate(claims)
    if info is None:
        raise UNAUTHORIZED
    return info


CurrentSession = Annotated[SessionInfo, Depends(current_session)]


def require_role(*roles: Role) -> Callable[[SessionInfo], Awaitable[SessionInfo]]:
    async def check(session: CurrentSession) -> SessionInfo:
        if session.role not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="forbidden")
        return session

    return check


AdminSession = Annotated[SessionInfo, Depends(require_role(Role.ADMIN))]


async def _verified(request: Request, path: str) -> MediaGrant:
    """Verify a signature over ``path`` and check that user and target are still allowed."""
    try:
        grant = request.app.state.media_signer.verify(path, dict(request.query_params))
    except InvalidMediaUrlError as error:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="invalid_url") from error
    info = await request.app.state.session_cache.get(grant.target_id)
    if info is not None and info.user_id == grant.user_id:
        return grant
    # A URL handed to an output zone (spec: playback, Delivery to outputs).
    outputs = getattr(request.app.state, "outputs", None)
    if (
        info is None
        and outputs is not None
        and await outputs.allows(grant.user_id, grant.target_id)
    ):
        return grant
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="revoked")


async def media_grant(request: Request) -> MediaGrant:
    """Verify a signed media URL and check that user and target are still allowed."""
    return await _verified(request, request.url.path)


async def image_grant(request: Request) -> MediaGrant:
    """Verify an image URL: the signature covers the image prefix, not the single image."""
    if not request.url.path.startswith(f"{IMAGE_PREFIX}/"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="invalid_url")
    return await _verified(request, IMAGE_PREFIX)


MediaAccess = Annotated[MediaGrant, Depends(media_grant)]
ImageAccess = Annotated[MediaGrant, Depends(image_grant)]


async def _ticket_session(request: Request, path: str, ticket: str | None) -> SessionInfo:
    """The sign-in a ticket for ``path`` belongs to. ``revoked`` is said only of a correctly
    signed ticket whose sign-in has ended: the app stops only then (spec: playback, Access of
    the app's player)."""
    invalid = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid_ticket")
    if ticket is None or not ticket.isascii():
        raise invalid
    try:
        grant = request.app.state.media_signer.verify(path, dict(parse_qsl(ticket)))
    except InvalidMediaUrlError as error:
        raise invalid from error
    info = await request.app.state.session_cache.get(grant.target_id)
    if info is None or info.user_id != grant.user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="revoked")
    return info


async def player_session(
    request: Request,
    ticket: Annotated[str | None, Header(alias="Anthology-Player-Ticket")] = None,
) -> SessionInfo:
    """The ticket of the Android app's player: signed for one path, so that neither a media nor
    an image address is one; it opens the endpoints of the player and ends with the sign-in of
    the device."""
    return await _ticket_session(request, PLAYER_PATH, ticket)


async def download_session(
    request: Request,
    ticket: Annotated[str | None, Header(alias="Anthology-Download-Ticket")] = None,
) -> SessionInfo:
    """The ticket of the Android app's downloads (spec: offline, Access of the downloads)."""
    return await _ticket_session(request, DOWNLOADS_PATH, ticket)


PlayerSession = Annotated[SessionInfo, Depends(player_session)]
DownloadSession = Annotated[SessionInfo, Depends(download_session)]
