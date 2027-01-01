"""Helpers for tests of the Android app's player: a queue of generated tracks, its ticket and its
endpoints."""

import uuid
from typing import Any

from fastapi import FastAPI
from httpx import AsyncClient, Response
from sqlalchemy import select

from anthology.personal_data.models import PlayHistory
from anthology.playback.models import PlayQueue, PlayQueueEntry
from anthology.users.models import UserDevice
from tests.library_helpers import album
from tests.users_helpers import Account

API = "/api/v1"
QUEUE = f"{API}/playback/queue"
PROGRESS = f"{API}/playback/progress"
PAGES = f"{API}/playback/player/queue"
RETURN = f"{API}/playback/player/return"
TICKET = f"{API}/playback/player-ticket"


def header(ticket: str) -> dict[str, str]:
    return {"Anthology-Player-Ticket": ticket}


async def ticket_of(client: AsyncClient, account: Account) -> str:
    response = await client.post(TICKET, headers=account.headers)
    assert response.status_code == 200, response.text
    return response.json()["ticket"]


async def generated(app: FastAPI, count: int = 3, title: str = "Polarnacht") -> list:
    async with app.state.sessionmaker() as session, session.begin():
        _release, tracks = await album(
            session, "Nordlicht", title, [f"{title} {number}" for number in range(count)]
        )
    return tracks


async def start(client: AsyncClient, account: Account, tracks: list, **body: Any) -> None:
    response = await client.post(
        QUEUE, headers=account.headers, json={"ids": [str(track.id) for track in tracks], **body}
    )
    assert response.status_code == 200, response.text


async def queue_of(app: FastAPI, account: Account) -> PlayQueue:
    async with app.state.sessionmaker() as session:
        return await session.scalar(
            select(PlayQueue)
            .join(
                UserDevice,
                (UserDevice.user_id == PlayQueue.user_id)
                & (UserDevice.device_id == PlayQueue.device_id),
            )
            .where(UserDevice.device_id == uuid.UUID(account.device_id))
        )


async def entries(app: FastAPI, account: Account) -> list[str]:
    queue = await queue_of(app, account)
    async with app.state.sessionmaker() as session:
        return [
            str(entry_id)
            for entry_id in await session.scalars(
                select(PlayQueueEntry.id)
                .where(PlayQueueEntry.queue_id == queue.id)
                .order_by(PlayQueueEntry.position, PlayQueueEntry.id)
            )
        ]


async def plays(app: FastAPI) -> list[PlayHistory]:
    async with app.state.sessionmaker() as session:
        return list(await session.scalars(select(PlayHistory).order_by(PlayHistory.played_at)))


async def pages(
    client: AsyncClient, ticket: str, *, limit: int = 500, **params: Any
) -> list[dict[str, Any]]:
    """Every page from the start (or from ``params``) to the end of the queue."""
    found = []
    while True:
        response = await client.get(
            PAGES, headers=header(ticket), params={"limit": limit, **params}
        )
        assert response.status_code == 200, response.text
        found.append(response.json())
        if found[-1]["next_after"] is None:
            return found
        params = {"after": found[-1]["next_after"]}


async def progress(client: AsyncClient, ticket: str, entry_id: str | None, **body: Any) -> Response:
    request = {
        "entry_id": entry_id,
        "by": 0,
        "position_ms": 0,
        "playing": True,
        "addresses": [],
        **body,
    }
    return await client.post(PROGRESS, headers=header(ticket), json=request)
