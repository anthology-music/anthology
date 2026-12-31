"""Helpers for tests of renewed sign-ins (spec: users, Refresh token rotation)."""

import asyncio
import uuid

from fastapi import FastAPI
from httpx import AsyncClient, Response

from anthology.core.security import AccessClaims, decode_access_token
from anthology.users.models import UserDevice
from tests.users_helpers import Account


async def renew(client: AsyncClient, refresh_token: str) -> Response:
    return await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})


async def renewed(client: AsyncClient, refresh_token: str) -> Account:
    """Renew with a token that has to be accepted."""
    response = await renew(client, refresh_token)
    assert response.status_code == 200, response.text
    data = response.json()
    return Account(data["access_token"], data["refresh_token"], data["device_id"], data["user"])


async def signed_out(client: AsyncClient, *accounts: Account) -> None:
    for account in accounts:
        assert (await client.get("/api/v1/me", headers=account.headers)).status_code == 401
        assert (await renew(client, account.refresh_token)).status_code == 401


def claims_of(app: FastAPI, account: Account) -> AccessClaims:
    return decode_access_token(app.state.token_key, account.access_token)


async def row(app: FastAPI, refresh_token: str) -> UserDevice:
    async with app.state.sessionmaker() as session:
        return await session.get_one(UserDevice, uuid.UUID(refresh_token.partition(".")[0]))


async def confirmed(app: FastAPI, account: Account) -> None:
    """Wait until the replaced refresh token is no longer accepted (the write may take longer
    than the request that started it)."""
    async with asyncio.timeout(10):
        while await _replaced_accepted(app, account):  # noqa: ASYNC110  (nothing signals it)
            await asyncio.sleep(0.02)


async def _replaced_accepted(app: FastAPI, account: Account) -> bool:
    return (await row(app, account.refresh_token)).previous_refresh_token_hash is not None
