"""REST routes of publishers (spec: publishers): the administration for admins (``router``),
including the upload and import of catalogue files, and searching works and unlinking editions
for editors and admins (``works_router``)."""

import json
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from anthology.api.deps import AdminSession, require_role
from anthology.db import get_session
from anthology.publishers import editions, importing, profiles, searching, service
from anthology.publishers.adapters.base import ConfigError, reads_catalogue, uses_model
from anthology.publishers.models import Publisher, PublisherTest
from anthology.publishers.schemas import (
    ActivateIn,
    AdapterOut,
    CatalogueImportIn,
    CatalogueOut,
    CataloguePreviewOut,
    CatalogueUploadOut,
    ConfigFieldOut,
    HitOut,
    LanguageModelInfoOut,
    LanguageModelOut,
    PluginOut,
    ProfileChangeOut,
    ProfileCompareIn,
    ProfileCompareOut,
    ProfileReadIn,
    ProfileReadOut,
    ProfileUpdateIn,
    ProfileValuesOut,
    PublisherIn,
    PublisherOut,
    PublisherPatch,
    RequestOut,
    SearchStartedOut,
    StartedJobOut,
    TestIn,
    TestOut,
)
from anthology.publishers.spreadsheet import FileError
from anthology.users.models import Role
from anthology.users.service import SessionInfo

router = APIRouter(tags=["publishers"], dependencies=[Depends(require_role(Role.ADMIN))])

Session = Annotated[AsyncSession, Depends(get_session)]
works_router = APIRouter(tags=["publishers"])
Editor = Annotated[SessionInfo, Depends(require_role(Role.ADMIN, Role.EDITOR))]


def _access(request: Request) -> service.PublisherAccess:
    return request.app.state.publishers


def _error(
    error: service.PublisherServiceError | ConfigError | profiles.ProfileError,
) -> HTTPException:
    if isinstance(error, profiles.ProfileError):
        return HTTPException(
            status.HTTP_409_CONFLICT
            if error.code in profiles.CONFLICTS
            else status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": error.code, **error.data} if error.data else error.code,
        )
    if isinstance(error, ConfigError):
        return HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": "invalid_config", "field": error.field, "reason": error.reason},
        )
    missing = error.code in ("not_found", "upload_missing")
    code = status.HTTP_404_NOT_FOUND if missing else status.HTTP_409_CONFLICT
    return HTTPException(code, detail=error.code)


def _file_error(error: FileError) -> HTTPException:
    return HTTPException(
        status.HTTP_413_CONTENT_TOO_LARGE
        if error.code == "file_too_large"
        else status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail={"code": error.code, "limit": error.limit} if error.limit else error.code,
    )


ERRORS = (service.PublisherServiceError, ConfigError, profiles.ProfileError)


async def _out(request: Request, session: AsyncSession, publisher: Publisher) -> PublisherOut:
    profile = await service.profile_of(session, publisher.id)
    return PublisherOut(
        id=str(publisher.id),
        name=publisher.name,
        country=publisher.country,
        website=publisher.website,
        adapter_type=publisher.adapter_type,
        adapter_config=service.config_of(publisher),
        rate_limit_per_min=publisher.rate_limit_per_min,
        status=service.status_of(publisher, _access(request).adapters),
        active=publisher.active,
        config_version=publisher.config_version,
        terms_confirmed_by=str(publisher.terms_confirmed_by)
        if publisher.terms_confirmed_by
        else None,
        terms_confirmed_at=publisher.terms_confirmed_at,
        last_queried_at=publisher.last_queried_at,
        profile_ref=publisher.profile_ref,
        profile_url=profile.url if profile else None,
    )


def _test_out(test: PublisherTest) -> TestOut:
    requests: list[dict[str, Any]] = json.loads(test.requests_json)
    return TestOut(
        state=test.state,
        code=test.code,
        detail=test.detail,
        job_id=str(test.job_id) if test.job_id else None,
        title=test.query_title,
        person=test.query_person,
        config_version=test.config_version,
        started_at=test.started_at,
        hits=[HitOut.model_validate(hit) for hit in json.loads(test.hits_json)],
        requests=[RequestOut.model_validate(line) for line in requests],
    )


@router.get("/publishers/adapters")
async def adapters(request: Request) -> list[AdapterOut]:
    """The installed adapter types and the inputs of their configuration."""
    return [
        AdapterOut(
            type=name,
            fields=[
                ConfigFieldOut(
                    name=item.name, kind=item.kind, required=item.required, default=item.default
                )
                for item in adapter.fields
            ],
            reads_catalogue=reads_catalogue(adapter),
        )
        for name, adapter in sorted(_access(request).adapters.items())
    ]


@router.get("/publishers/language-model")
async def language_model(request: Request) -> LanguageModelInfoOut:
    """The configured language model and the adapter types that need one."""
    access = _access(request)
    model = access.language_model
    needing = {name for name, adapter in access.adapters.items() if uses_model(adapter)}
    needing |= getattr(access.adapters, "modelless", frozenset())
    return LanguageModelInfoOut(
        model=None if model is None else LanguageModelOut(name=model.name, host=model.host),
        adapters=sorted(needing),
    )


@router.get("/publishers/plugins")
async def plugins(request: Request) -> list[PluginOut]:
    """The plugins of the plugin folder, loaded at the start of the server."""
    return [
        PluginOut(
            name=plugin.name,
            version=plugin.version,
            license=plugin.license,
            adapters=plugin.adapters,
            state=plugin.state,
            reason=plugin.reason,
        )
        for plugin in request.app.state.publisher_plugins
    ]


@router.post("/publishers/profiles/read")
async def read_profile(request: Request, session: Session, body: ProfileReadIn) -> ProfileReadOut:
    """Read a profile to fill the form of a new publisher; nothing is stored."""
    access = _access(request)
    try:
        url = None
        if body.url is None:
            document = body.document
        else:
            url = str(profiles.address(body.url))
            document = await profiles.fetch(access.network, url)
        profile = profiles.parse(document)
        found = profiles.normalise(profile, access.adapters)
    except profiles.ProfileError as error:
        raise _error(error) from error
    same_profile, same_name = await service.profile_users(session, profile.id, found["name"])
    return ProfileReadOut(
        document=document,
        url=url,
        profile=ProfileValuesOut(id=profile.id, version=profile.version, **found),
        same_profile=same_profile,
        same_name=same_name,
    )


@router.post("/publishers", status_code=status.HTTP_201_CREATED)
async def create(
    request: Request, session: Session, current: AdminSession, body: PublisherIn
) -> PublisherOut:
    try:
        async with session.begin():
            publisher = await service.create(
                session, _access(request).adapters, body, current.user_id
            )
    except ERRORS as error:
        raise _error(error) from error
    except IntegrityError as error:  # the same name, saved at the same time
        raise HTTPException(status.HTTP_409_CONFLICT, detail="duplicate_name") from error
    return await _out(request, session, publisher)


@router.get("/publishers/{publisher_id}")
async def read(request: Request, session: Session, publisher_id: uuid.UUID) -> PublisherOut:
    try:
        return await _out(request, session, await service.get(session, publisher_id))
    except ERRORS as error:
        raise _error(error) from error


@router.patch("/publishers/{publisher_id}")
async def change(
    request: Request,
    session: Session,
    current: AdminSession,
    publisher_id: uuid.UUID,
    body: PublisherPatch,
) -> PublisherOut:
    try:
        async with session.begin():
            publisher = await service.update_publisher(
                session, _access(request).adapters, publisher_id, body, current.user_id
            )
    except ERRORS as error:
        raise _error(error) from error
    except IntegrityError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="duplicate_name") from error
    return await _out(request, session, publisher)


@router.delete("/publishers/{publisher_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove(
    request: Request, session: Session, current: AdminSession, publisher_id: uuid.UUID
) -> None:
    try:
        async with session.begin():
            await service.delete_publisher(session, publisher_id, current.user_id)
    except ERRORS as error:
        raise _error(error) from error
    await _access(request).forget(publisher_id)


@router.delete("/publishers/{publisher_id}/profile")
async def remove_profile(
    request: Request, session: Session, current: AdminSession, publisher_id: uuid.UUID
) -> PublisherOut:
    """Forget the profile; the publisher keeps its settings and state."""
    try:
        async with session.begin():
            publisher = await service.remove_profile(session, publisher_id, current.user_id)
    except ERRORS as error:
        raise _error(error) from error
    return await _out(request, session, publisher)


@router.post("/publishers/{publisher_id}/profile/compare")
async def compare_profile(
    request: Request,
    session: Session,
    publisher_id: uuid.UUID,
    body: ProfileCompareIn | None = None,
) -> ProfileCompareOut:
    """What a newer version of the publisher's profile would change; nothing is stored."""
    access = _access(request)
    try:
        document = body.document if body else None
        if document is None:
            async with session.begin():
                url = await service.profile_address(session, publisher_id)
            document = await profiles.fetch(access.network, url)  # outside a transaction
        async with session.begin():
            comparison = await service.compare_profile(
                session, access.adapters, publisher_id, document
            )
    except ERRORS as error:
        raise _error(error) from error
    return ProfileCompareOut(
        document=document,
        version=comparison.version,
        current_version=comparison.current_version,
        changes=[
            ProfileChangeOut(
                field=change.field,
                current=change.current,
                new=change.new,
                conflict=change.conflict,
                take=not change.conflict,
            )
            for change in comparison.changes
        ],
        token=comparison.token,
    )


@router.post("/publishers/{publisher_id}/profile/update")
async def update_from_profile(
    request: Request,
    session: Session,
    current: AdminSession,
    publisher_id: uuid.UUID,
    body: ProfileUpdateIn,
) -> PublisherOut:
    """Apply the chosen values of a compared profile, completely or not at all."""
    try:
        async with session.begin():
            publisher = await service.update_from_profile(
                session,
                _access(request).adapters,
                publisher_id,
                body.document,
                body.token,
                body.take,
                current.user_id,
            )
    except service.PublisherServiceError as error:
        if error.code != "duplicate_name":
            raise _error(error) from error
        raise _error(ConfigError("name", "duplicate_name")) from error
    except (ConfigError, profiles.ProfileError) as error:
        raise _error(error) from error
    except IntegrityError as error:
        raise _error(ConfigError("name", "duplicate_name")) from error
    return await _out(request, session, publisher)


@router.get("/publishers/{publisher_id}/test")
async def last_test(request: Request, session: Session, publisher_id: uuid.UUID) -> TestOut | None:
    try:
        async with session.begin():
            test = await service.current_test(session, _access(request), publisher_id)
    except ERRORS as error:
        raise _error(error) from error
    return _test_out(test) if test else None


@router.post("/publishers/{publisher_id}/test", status_code=status.HTTP_202_ACCEPTED)
async def test_search(
    request: Request,
    session: Session,
    current: AdminSession,
    publisher_id: uuid.UUID,
    body: TestIn,
) -> TestOut:
    """Start a test search as a job, or return the running one."""
    try:
        async with session.begin():
            test = await service.start_test(
                session,
                _access(request),
                publisher_id,
                body.title,
                body.person,
                current.user_id,
            )
    except ERRORS as error:
        raise _error(error) from error
    return _test_out(test)


@router.post("/publishers/{publisher_id}/activate")
async def activate(
    request: Request,
    session: Session,
    current: AdminSession,
    publisher_id: uuid.UUID,
    body: ActivateIn,
) -> PublisherOut:
    access = _access(request)
    try:
        async with session.begin():
            active = (await service.get(session, publisher_id, lock=True)).active
            publisher = await service.activate(
                session, access, publisher_id, body.terms_confirmed, current.user_id
            )
            # A catalogue file is searched at once, without waiting for the daily run.
            if not active and access.reads_catalogue(publisher.adapter_type):
                await searching.start_file_search(session, access, publisher, current.user_id)
    except ERRORS as error:
        raise _error(error) from error
    return await _out(request, session, publisher)


@router.post("/publishers/{publisher_id}/deactivate")
async def deactivate(
    request: Request, session: Session, current: AdminSession, publisher_id: uuid.UUID
) -> PublisherOut:
    try:
        async with session.begin():
            publisher = await service.deactivate(session, publisher_id, current.user_id)
    except ERRORS as error:
        raise _error(error) from error
    return await _out(request, session, publisher)


@router.get("/publishers/{publisher_id}/catalogue")
async def read_catalogue(
    request: Request, session: Session, publisher_id: uuid.UUID
) -> CatalogueOut:
    try:
        return await importing.state(session, _access(request), publisher_id)
    except ERRORS as error:
        raise _error(error) from error


@router.post("/publishers/{publisher_id}/catalogue/files", status_code=status.HTTP_201_CREATED)
async def upload_catalogue(
    request: Request,
    session: Session,
    publisher_id: uuid.UUID,
    name: Annotated[str, Query(max_length=1000)] = "",
) -> CatalogueUploadOut:
    """A CSV or Excel file as the request body; nothing is imported."""
    access = _access(request)
    try:
        async with session.begin():
            await importing.catalogue_publisher(session, access, publisher_id)
        upload, file_name = await importing.receive(access, publisher_id, name, request.stream())
    except ERRORS as error:
        raise _error(error) from error
    except FileError as error:
        raise _file_error(error) from error
    return CatalogueUploadOut(upload=upload, file_name=file_name)


@router.get("/publishers/{publisher_id}/catalogue/files/{upload}")
async def preview_catalogue(
    request: Request,
    publisher_id: uuid.UUID,
    upload: str,
    sheet: Annotated[str | None, Query(max_length=255)] = None,
    heading_row: Annotated[int | None, Query(ge=1, le=20)] = None,
) -> CataloguePreviewOut:
    """The first rows of an upload, with the suggested or given heading row and columns."""
    try:
        return await importing.preview(_access(request), publisher_id, upload, sheet, heading_row)
    except ERRORS as error:
        raise _error(error) from error
    except FileError as error:
        raise _file_error(error) from error


@router.post("/publishers/{publisher_id}/catalogue/import", status_code=status.HTTP_202_ACCEPTED)
async def import_catalogue(
    request: Request,
    session: Session,
    current: AdminSession,
    publisher_id: uuid.UUID,
    body: CatalogueImportIn,
) -> StartedJobOut:
    """Import an upload as a job."""
    try:
        async with session.begin():
            job_id = await importing.start_import(
                session, _access(request), publisher_id, body, current.user_id
            )
    except ERRORS as error:
        raise _error(error) from error
    return StartedJobOut(job_id=str(job_id))


@works_router.post("/works/{work_id}/publisher-search", status_code=status.HTTP_202_ACCEPTED)
async def search_work(
    request: Request, session: Session, editor: Editor, work_id: uuid.UUID
) -> SearchStartedOut:
    """Search the work at all active publishers, or return the running search."""
    try:
        async with session.begin():
            job_id = await searching.start_search(
                session, _access(request), work_id, editor.user_id
            )
    except searching.SearchError as error:
        code = status.HTTP_404_NOT_FOUND if error.code == "not_found" else status.HTTP_409_CONFLICT
        raise HTTPException(code, detail=error.code) from error
    return SearchStartedOut(job_id=str(job_id))


@works_router.delete(
    "/works/{work_id}/editions/{publication_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def unlink_edition(
    session: Session, editor: Editor, work_id: uuid.UUID, publication_id: uuid.UUID
) -> None:
    await _edition(session, editions.unlink, work_id, publication_id, editor)


@works_router.put(
    "/works/{work_id}/editions/{publication_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def restore_edition(
    session: Session, editor: Editor, work_id: uuid.UUID, publication_id: uuid.UUID
) -> None:
    """Undo an unlink."""
    await _edition(session, editions.restore, work_id, publication_id, editor)


async def _edition(session, change, work_id, publication_id, editor: SessionInfo) -> None:
    try:
        async with session.begin():
            await change(session, work_id, publication_id, user_id=editor.user_id)
    except editions.EditionError as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=error.code) from error
