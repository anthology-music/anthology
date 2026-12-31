"""REST routes of the apps (spec: client-apps). Files are served by signed media addresses."""

import asyncio
import re
from typing import Annotated
from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse

from anthology.api.deps import CurrentSession, MediaAccess
from anthology.client_apps import packages
from anthology.client_apps.schemas import AppsOut, AuthorityOut, PackageOut, UpdateOut
from anthology.client_apps.service import (
    RELEASES_URL,
    AppPackages,
    NotOffered,
    PackageState,
    UnknownPackage,
)

router = APIRouter(tags=["client-apps"])

URL_TTL_SECONDS = 3_600
AUTHORITY_NAME = "anthology-authority.crt"
_VERSION = re.compile(
    r"(\d{1,9})\.(\d{1,9})\.(\d{1,9})(?:-([0-9A-Za-z.-]{1,64}))?(?:\+[0-9A-Za-z.-]{1,64})?"
)
_HOST = re.compile(r"[A-Za-z0-9.\-_:\[\]]+")


def _apps(request: Request) -> AppPackages:
    return request.app.state.client_apps


def _signed(request: Request, current: CurrentSession, name: str, **params: str) -> str:
    path = request.app.url_path_for(name, **params)
    query = request.app.state.media_signer.sign(
        path, current.user_id, current.user_device_id, URL_TTL_SECONDS
    )
    return f"{path}?{urlencode(query)}"


def _package(request: Request, current: CurrentSession, state: PackageState) -> PackageOut:
    offer = state.offer
    return PackageOut(
        id=state.id,
        purposes=list(state.purposes),
        state=state.state,
        reason=state.reason,
        job_id=state.job_id,
        name=offer.entry.name if offer else None,
        size=offer.entry.size if offer else None,
        url=_signed(request, current, "media_download_app", package=state.id) if offer else None,
        retry_at=state.retry_at,
        can_fetch=state.can_fetch,
    )


@router.get("/apps")
async def list_apps(request: Request, current: CurrentSession) -> AppsOut:
    """The packages of the apps in this server's version. Asking fetches nothing."""
    apps = _apps(request)
    return AppsOut(
        version=apps.version or None,
        reason=apps.reason,
        releases_url=RELEASES_URL,
        packages=[_package(request, current, state) for state in await apps.states()],
    )


@router.post("/apps/{package}/fetch")
async def fetch_app(request: Request, current: CurrentSession, package: str) -> PackageOut:
    """The user asks for a package: it is fetched in the background if it is not there."""
    try:
        state = await _apps(request).request(package, current.user_id)
    except UnknownPackage as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="unknown_package") from error
    except NotOffered as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=error.code) from error
    return _package(request, current, state)


@router.get(
    "/apps/update/{package}",
    response_model=UpdateOut,
    responses={204: {"description": "nothing newer"}, 409: {"description": "not available"}},
)
async def update_app(
    request: Request,
    current: CurrentSession,
    package: str,
    version: Annotated[str, Query(max_length=128)],
    origin: Annotated[str, Query(max_length=300)],
) -> UpdateOut | Response:
    """What Tauri's updater asks: ``version`` is the app's, ``origin`` the address the app
    knows the server by (the server does not know it behind a proxy)."""
    apps = _apps(request)
    if "update" not in packages.PACKAGES.get(package, ()):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="unknown_package")
    if apps.reason is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=apps.reason)
    installed = semver(version)
    if installed is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="invalid_version")
    base = plain_origin(origin)
    if base is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="invalid_origin")
    if semver(apps.version) <= installed:
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    offer, _problem = await apps.find(package)
    if offer is None or offer.entry.signature is None:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="not_available")
    return UpdateOut(
        version=apps.version,
        url=base + _signed(request, current, "media_download_app", package=package),
        signature=offer.entry.signature,
    )


def semver(value: str) -> tuple | None:
    """A version as a key that sorts as semantic versions do (candidates before their
    release); None if it cannot be read."""
    match = _VERSION.fullmatch(value)
    if match is None:
        return None
    numbers = tuple(int(part) for part in match.group(1, 2, 3))
    if match[4] is None:
        return (*numbers, 1, ())
    identifiers = tuple(
        (0, int(part), "") if part.isdigit() else (1, 0, part) for part in match[4].split(".")
    )
    return (*numbers, 0, identifiers)


def plain_origin(value: str) -> str | None:
    """``scheme://host[:port]``, or None: nothing else may become part of an address."""
    try:
        parts = urlsplit(value)
        _ = parts.port
    except ValueError:
        return None
    if (
        parts.scheme not in ("http", "https")
        or not parts.hostname
        or not _HOST.fullmatch(parts.netloc)
        or parts.path not in ("", "/")
        or "?" in value
        or "#" in value
    ):
        return None
    return f"{parts.scheme}://{parts.netloc}"


@router.get("/media/apps/{package}", name="media_download_app")
async def media_download_app(request: Request, _grant: MediaAccess, package: str) -> FileResponse:
    """A verified package as an attachment, with range requests."""
    try:
        offer, _problem = await _apps(request).find(package)
    except UnknownPackage as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="unknown_package") from error
    if offer is None or not await asyncio.to_thread(offer.path.is_file):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="not_available")
    return FileResponse(
        offer.path,
        filename=offer.entry.name,
        media_type=packages.media_type(package),
        headers={"Cache-Control": "private, no-store"},
    )


@router.get("/apps/authority", responses={404: {"description": "no authority configured"}})
async def app_authority(request: Request, current: CurrentSession) -> AuthorityOut:
    """The certificate of the operator's authority, if one is configured."""
    authority = request.app.state.authority
    if authority is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="no_authority")
    return AuthorityOut(
        name=authority.name,
        fingerprint_sha256=authority.fingerprint,
        not_valid_after=authority.not_after,
        expired=authority.expired,
        url=_signed(request, current, "media_download_authority"),
    )


@router.get("/media/authority", name="media_download_authority")
async def media_download_authority(request: Request, _grant: MediaAccess) -> Response:
    authority = request.app.state.authority
    if authority is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="no_authority")
    return Response(
        authority.pem,
        media_type="application/x-x509-ca-cert",
        headers={
            "Content-Disposition": f'attachment; filename="{AUTHORITY_NAME}"',
            "Cache-Control": "private, no-store",
        },
    )
