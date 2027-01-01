"""Operational endpoints: liveness (``/health``) and readiness (``/ready``)."""

import logging

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError

from anthology import __version__
from anthology.core.services import ServiceStatus
from anthology.db.migrations import current_revisions, head_revisions

logger = logging.getLogger(__name__)

router = APIRouter(tags=["operations"])
FEATURES = ["offline", "offline-player"]


class Health(BaseModel):
    status: str
    # For a release build, the release as in its tag (``0.2.0-rc.1``, not ``0.2.0rc1``).
    version: str
    # False: this build is no release, so there are no packages of the apps for it.
    release: bool
    # Abilities an app has to ask for: the version is no reliable sign (spec: offline,
    # Installed apps only).
    features: list[str] = []


class Readiness(BaseModel):
    status: str
    database: str
    migrations: str
    # Status per service (e.g. tagger); informational, readiness does not depend on it.
    services: dict[str, str] = {}


@router.get("/health")
async def health(request: Request) -> Health:
    release = request.app.state.settings.release_version
    return Health(
        status="ok", version=release or __version__, release=bool(release), features=FEATURES
    )


@router.get("/ready", responses={503: {"model": Readiness}})
async def ready(request: Request) -> Readiness:
    engine = request.app.state.engine
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        current = await current_revisions(engine)
    except (SQLAlchemyError, OSError):
        logger.warning("database not reachable", exc_info=True)
        return _not_ready(database="unreachable", migrations="unknown")

    if current != head_revisions(request.app.state.settings):
        return _not_ready(database="ok", migrations="behind")
    async with request.app.state.sessionmaker() as session:
        services = {
            service.name: service.status.value
            for service in await session.scalars(select(ServiceStatus))
        }
    return Readiness(status="ready", database="ok", migrations="current", services=services)


def _not_ready(*, database: str, migrations: str) -> JSONResponse:
    body = Readiness(status="not_ready", database=database, migrations=migrations)
    return JSONResponse(status_code=503, content=body.model_dump())
