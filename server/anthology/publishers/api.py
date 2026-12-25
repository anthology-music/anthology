"""REST routes of publishers (spec: publishers): the administration for admins (``router``),
and searching works and unlinking editions for editors and admins (``works_router``)."""

import json
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from anthology.api.deps import AdminSession, require_role
from anthology.db import get_session
from anthology.publishers import editions, searching, service
from anthology.publishers.adapters.base import ConfigError
from anthology.publishers.models import Publisher, PublisherTest
from anthology.publishers.schemas import (
    ActivateIn,
    AdapterOut,
    ConfigFieldOut,
    HitOut,
    PublisherIn,
    PublisherOut,
    PublisherPatch,
    RequestOut,
    SearchStartedOut,
    TestIn,
    TestOut,
)
from anthology.users.models import Role
from anthology.users.service import SessionInfo

router = APIRouter(tags=["publishers"], dependencies=[Depends(require_role(Role.ADMIN))])

Session = Annotated[AsyncSession, Depends(get_session)]
works_router = APIRouter(tags=["publishers"])
Editor = Annotated[SessionInfo, Depends(require_role(Role.ADMIN, Role.EDITOR))]


def _access(request: Request) -> service.PublisherAccess:
    return request.app.state.publishers


def _error(error: service.PublisherServiceError | ConfigError) -> HTTPException:
    if isinstance(error, ConfigError):
        return HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": "invalid_config", "field": error.field, "reason": error.reason},
        )
    code = status.HTTP_404_NOT_FOUND if error.code == "not_found" else status.HTTP_409_CONFLICT
    return HTTPException(code, detail=error.code)


ERRORS = (service.PublisherServiceError, ConfigError)


def _out(request: Request, publisher: Publisher) -> PublisherOut:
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
        )
        for name, adapter in sorted(_access(request).adapters.items())
    ]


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
    return _out(request, publisher)


@router.get("/publishers/{publisher_id}")
async def read(request: Request, session: Session, publisher_id: uuid.UUID) -> PublisherOut:
    try:
        return _out(request, await service.get(session, publisher_id))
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
    return _out(request, publisher)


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
    try:
        async with session.begin():
            publisher = await service.activate(
                session, _access(request), publisher_id, body.terms_confirmed, current.user_id
            )
    except ERRORS as error:
        raise _error(error) from error
    return _out(request, publisher)


@router.post("/publishers/{publisher_id}/deactivate")
async def deactivate(
    request: Request, session: Session, current: AdminSession, publisher_id: uuid.UUID
) -> PublisherOut:
    try:
        async with session.begin():
            publisher = await service.deactivate(session, publisher_id, current.user_id)
    except ERRORS as error:
        raise _error(error) from error
    return _out(request, publisher)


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
