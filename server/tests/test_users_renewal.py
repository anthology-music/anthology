"""The first use of a renewed sign-in ends the grace of the replaced refresh token (spec: users,
Refresh token rotation; change interrupted-sign-in-renewal, decision 2)."""

import asyncio
import logging
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from urllib.parse import urlencode
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event, text, update

from anthology.api.app import create_app
from anthology.core.config import Settings
from anthology.core.media_urls import IMAGE_PREFIX, PLAYER_PATH
from anthology.core.security import create_access_token
from anthology.users.models import UserDevice
from anthology.users.service import SessionCache
from tests.renewal_helpers import claims_of, confirmed, renew, renewed, row, signed_out
from tests.users_helpers import Account, setup_admin
from tests.ws_helpers import ws_connect

pytestmark = pytest.mark.usefixtures("clean_db")


async def refused(client: AsyncClient, replaced: Account, latest: Account) -> None:
    """The replaced token is taken for stolen and signs the device out."""
    assert (await renew(client, replaced.refresh_token)).status_code == 401
    await signed_out(client, latest)


@contextmanager
def confirming_writes(app: FastAPI) -> Iterator[list[str]]:
    """The statements that stop a replaced refresh token from being accepted."""
    statements: list[str] = []

    def record(_connection, _cursor, statement: str, *_args) -> None:
        if statement.startswith("UPDATE user_devices SET previous_refresh_token_hash"):
            statements.append(statement)

    engine = app.state.engine.sync_engine
    event.listen(engine, "before_cursor_execute", record)
    try:
        yield statements
    finally:
        event.remove(engine, "before_cursor_execute", record)


@pytest.mark.scenario("users > Refresh token rotation > Stolen refresh token")
async def test_the_replaced_token_is_refused_after_a_request_with_the_new_access_token(
    app: FastAPI, client: AsyncClient
) -> None:
    before = await setup_admin(client)
    after = await renewed(client, before.refresh_token)

    assert (await client.get("/api/v1/me", headers=after.headers)).status_code == 200
    await confirmed(app, after)

    await refused(client, before, after)


@pytest.mark.scenario("users > Refresh token rotation > Stolen refresh token")
async def test_the_replaced_token_is_refused_after_hello_with_the_new_access_token(
    app: FastAPI, client: AsyncClient
) -> None:
    before = await setup_admin(client)
    after = await renewed(client, before.refresh_token)

    async with ws_connect(app) as ws:
        await ws.hello(after.access_token)
    await confirmed(app, after)

    await refused(client, before, after)


@pytest.mark.scenario("users > Refresh token rotation > Stolen refresh token")
async def test_the_replaced_token_is_refused_after_auth_with_the_new_access_token(
    app: FastAPI, client: AsyncClient
) -> None:
    before = await setup_admin(client)

    async with ws_connect(app) as ws:
        await ws.hello(before.access_token)
        after = await renewed(client, before.refresh_token)
        assert (await row(app, after.refresh_token)).previous_refresh_token_hash is not None
        await ws.send("auth", token=after.access_token)
        await confirmed(app, after)

    await refused(client, before, after)


async def test_many_requests_at_once_make_one_write(app: FastAPI, client: AsyncClient) -> None:
    before = await setup_admin(client)
    after = await renewed(client, before.refresh_token)

    with confirming_writes(app) as writes:
        answers = await asyncio.gather(
            *(client.get("/api/v1/me", headers=after.headers) for _ in range(20))
        )
        await confirmed(app, after)
        answers.append(await client.get("/api/v1/me", headers=after.headers))

    assert {answer.status_code for answer in answers} == {200}
    assert len(writes) == 1


@pytest.fixture
async def quiet_app(settings: Settings, engine) -> AsyncIterator[FastAPI]:
    """Without background tasks, which would fail while a test locks the database."""
    app = create_app(settings.model_copy(update={"background_tasks": False}))
    async with app.router.lifespan_context(app):
        yield app


async def test_a_locked_database_holds_no_request_up_and_a_later_one_confirms(
    quiet_app: FastAPI, caplog: pytest.LogCaptureFixture
) -> None:
    app = quiet_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        before = await setup_admin(client)
        after = await renewed(client, before.refresh_token)
        cache = app.state.session_cache

        with caplog.at_level(logging.WARNING, "anthology.users.service"):
            async with app.state.engine.connect() as holder:
                await holder.execute(update(UserDevice).values(renewal=UserDevice.renewal))
                # Returns while the write waits: SQLite gives up after 5 s, PostgreSQL never.
                async with asyncio.timeout(4):
                    answer = await client.get("/api/v1/me", headers=after.headers)
                [write] = cache._writes
                if app.state.engine.dialect.name == "postgresql":
                    async with app.state.engine.connect() as other:
                        await other.execute(
                            text(
                                "SELECT pg_cancel_backend(pid) FROM pg_stat_activity "
                                "WHERE wait_event_type = 'Lock' AND query LIKE "
                                "'UPDATE user_devices SET previous_refresh_token_hash%'"
                            )
                        )
                await asyncio.wait_for(write, 20)
                await holder.rollback()

        assert answer.status_code == 200
        assert (await row(app, after.refresh_token)).previous_refresh_token_hash is not None
        assert "confirming the renewal" in caplog.text
        for token in (before.refresh_token, after.refresh_token, after.access_token):
            assert token.rpartition(".")[2] not in caplog.text

        assert (await client.get("/api/v1/me", headers=after.headers)).status_code == 200
        await confirmed(app, after)
        await refused(client, before, after)


@pytest.mark.scenario("users > Refresh token rotation > Stolen refresh token")
async def test_another_process_with_an_older_entry_confirms_too(
    app: FastAPI, client: AsyncClient
) -> None:
    before = await setup_admin(client)
    other = SessionCache(app.state.sessionmaker, ttl_seconds=600)
    assert await other.get(claims_of(app, before).user_device_id) is not None
    after = await renewed(client, before.refresh_token)

    # The renewal dropped the entry of its own process only.
    assert await other.authenticate(claims_of(app, after)) is not None
    await confirmed(app, after)

    await refused(client, before, after)


async def test_a_token_without_renewal_or_of_the_one_before_confirms_nothing(
    app: FastAPI, client: AsyncClient
) -> None:
    signed_in = await setup_admin(client)
    lost = await renewed(client, signed_in.refresh_token)
    received = await renewed(client, signed_in.refresh_token)
    claims = claims_of(app, received)
    # As issued before the update.
    old, _ = create_access_token(
        app.state.token_key, claims.user_id, claims.user_device_id, "admin", 60
    )

    with confirming_writes(app) as writes:
        for headers in (lost.headers, signed_in.headers, {"Authorization": f"Bearer {old}"}):
            assert (await client.get("/api/v1/me", headers=headers)).status_code == 200

    assert writes == []
    await renewed(client, signed_in.refresh_token)


async def test_signed_addresses_and_the_player_ticket_confirm_nothing(
    app: FastAPI, client: AsyncClient
) -> None:
    before = await setup_admin(client)
    claims = claims_of(app, before)
    signer = app.state.media_signer
    target = (claims.user_id, claims.user_device_id, 60)
    await renewed(client, before.refresh_token)

    with confirming_writes(app) as writes:
        image = await client.get(
            f"{IMAGE_PREFIX}/{uuid4()}/64", params=signer.sign(IMAGE_PREFIX, *target)
        )
        progress = await client.post(
            PLAYER_PATH,
            headers={"Anthology-Player-Ticket": urlencode(signer.sign(PLAYER_PATH, *target))},
            json={"entry_id": None, "by": 0, "position_ms": 0, "playing": False, "addresses": []},
        )

    # Both were let in: there is no such image, and the player has an empty queue.
    assert (image.status_code, progress.status_code) == (404, 200)
    assert writes == []
    await renewed(client, before.refresh_token)
