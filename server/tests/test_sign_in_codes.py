"""One-time codes that sign in a further device (spec: users, One-time sign-in codes)."""

import asyncio
import json
import uuid
from datetime import datetime, timedelta

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from sqlalchemy import select, update

from anthology.core.changes import AuditLog
from anthology.db.types import utcnow
from anthology.users import service
from anthology.users.models import SignInCode, UserDevice
from tests.users_helpers import PASSWORD, Account, create_user, device, login, setup_admin

pytestmark = pytest.mark.usefixtures("clean_db")

REJECTION = {"detail": "invalid_code"}


async def create_code(client: AsyncClient, account: Account) -> str:
    response = await client.post("/api/v1/auth/codes", headers=account.headers)
    assert response.status_code == 201, response.text
    return response.json()["code"]


async def redeem(client: AsyncClient, code: str, name: str = "Desktop app") -> Response:
    return await client.post(
        "/api/v1/auth/codes/redeem", json={"code": code, "device": device(name)}
    )


def rejected(response: Response) -> None:
    assert (response.status_code, response.json()) == (401, REJECTION)


async def stored(app: FastAPI) -> list[SignInCode]:
    async with app.state.sessionmaker() as session:
        return list((await session.scalars(select(SignInCode))).all())


@pytest.mark.scenario("users > One-time sign-in codes > Code redeemed")
async def test_a_code_signs_the_device_in_as_its_creator(client: AsyncClient) -> None:
    admin = await setup_admin(client)
    await create_user(client, admin, "kid")
    kid = await login(client, "kid")
    code = await create_code(client, kid)

    response = await redeem(client, code)

    assert response.status_code == 200, response.text
    signed_in = response.json()
    assert signed_in["user"]["username"] == "kid"
    headers = {"Authorization": f"Bearer {signed_in['access_token']}"}
    assert (await client.get("/api/v1/me", headers=headers)).json()["username"] == "kid"
    devices = (await client.get("/api/v1/me/devices", headers=kid.headers)).json()["items"]
    assert {(item["device_id"], item["name"]) for item in devices} >= {
        (signed_in["device_id"], "Desktop app")
    }
    refreshed = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": signed_in["refresh_token"]}
    )
    assert refreshed.status_code == 200


async def test_a_code_is_long_random_and_stored_only_as_a_hash(
    client: AsyncClient, app: FastAPI
) -> None:
    admin = await setup_admin(client)

    response = await client.post("/api/v1/auth/codes", headers=admin.headers)

    code = response.json()["code"]
    assert len(code) == 43
    assert set(code) <= set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_")
    lifetime = datetime.fromisoformat(response.json()["expires_at"]) - utcnow()
    assert timedelta(minutes=4) < lifetime <= timedelta(minutes=5)
    [row] = await stored(app)
    assert code not in (row.code_hash, str(row.user_id), str(row.user_device_id))


async def test_creating_a_code_needs_a_sign_in(client: AsyncClient) -> None:
    await setup_admin(client)

    assert (await client.post("/api/v1/auth/codes")).status_code == 401


@pytest.mark.scenario("users > One-time sign-in codes > Code used twice or too late")
async def test_a_used_replaced_expired_or_unknown_code_gets_one_answer(
    client: AsyncClient, app: FastAPI
) -> None:
    admin = await setup_admin(client)

    used = await create_code(client, admin)
    assert (await redeem(client, used)).status_code == 200
    rejected(await redeem(client, used))

    replaced = await create_code(client, admin)
    latest = await create_code(client, admin)
    rejected(await redeem(client, replaced))

    async with app.state.sessionmaker() as session, session.begin():
        await session.execute(update(SignInCode).values(expires_at=utcnow() - timedelta(seconds=1)))
    rejected(await redeem(client, latest))

    rejected(await redeem(client, "never-created"))


@pytest.mark.scenario("users > One-time sign-in codes > Code used twice or too late")
async def test_a_code_of_a_deactivated_account_gets_the_same_answer(
    client: AsyncClient, app: FastAPI
) -> None:
    admin = await setup_admin(client)
    user = await create_user(client, admin, "kid")
    code = await create_code(client, await login(client, "kid"))

    response = await client.patch(
        f"/api/v1/users/{user['id']}", headers=admin.headers, json={"active": False}
    )

    assert response.status_code == 200
    rejected(await redeem(client, code))
    # Also if the code outlived the deactivation.
    async with app.state.sessionmaker() as session, session.begin():
        row = await session.scalar(
            select(UserDevice).where(UserDevice.user_id == uuid.UUID(user["id"]))
        )
        session.add(
            SignInCode(
                user_id=uuid.UUID(user["id"]),
                code_hash=service.hash_sign_in_code("left-over"),
                user_device_id=row.id,
                expires_at=utcnow() + timedelta(minutes=5),
            )
        )
    rejected(await redeem(client, "left-over"))


@pytest.mark.scenario("users > One-time sign-in codes > Creating device signed out")
async def test_signing_the_creating_device_out_rejects_its_code(client: AsyncClient) -> None:
    admin = await setup_admin(client)
    phone = await login(client, "admin")
    code = await create_code(client, phone)

    response = await client.delete(f"/api/v1/me/devices/{phone.device_id}", headers=admin.headers)

    assert response.status_code == 204
    rejected(await redeem(client, code))


@pytest.mark.scenario("users > One-time sign-in codes > Creating device signed out")
async def test_the_code_stays_invalid_after_the_device_signed_in_again(
    client: AsyncClient,
) -> None:
    admin = await setup_admin(client)
    phone = await login(client, "admin")
    code = await create_code(client, phone)

    await client.delete(f"/api/v1/me/devices/{phone.device_id}", headers=admin.headers)
    again = await login(client, "admin", device_id=phone.device_id)

    assert again.device_id == phone.device_id
    rejected(await redeem(client, code))


@pytest.mark.parametrize("way", ["logout", "other account", "password reset"])
@pytest.mark.scenario("users > One-time sign-in codes > Creating device signed out")
async def test_every_way_of_signing_a_device_out_drops_its_code(
    client: AsyncClient, way: str
) -> None:
    admin = await setup_admin(client)
    user = await create_user(client, admin, "kid")
    kid = await login(client, "kid")
    code = await create_code(client, kid)

    if way == "logout":
        response = await client.post("/api/v1/auth/logout", headers=kid.headers)
        assert response.status_code == 204
    elif way == "other account":
        await login(client, "admin", password=PASSWORD, device_id=kid.device_id)
    else:
        await client.post(
            f"/api/v1/users/{user['id']}/password",
            headers=admin.headers,
            json={"new_password": "brand new password"},
        )

    rejected(await redeem(client, code))


@pytest.mark.scenario("users > One-time sign-in codes > Creating device signed out")
async def test_a_signed_out_device_creates_no_code_while_its_session_is_cached(
    client: AsyncClient, app: FastAPI
) -> None:
    admin = await setup_admin(client)
    assert (await client.get("/api/v1/me", headers=admin.headers)).status_code == 200
    # As signed out by another server process: the cache here does not know yet.
    async with app.state.sessionmaker() as session, session.begin():
        await session.execute(update(UserDevice).values(revoked_at=utcnow()))

    response = await client.post("/api/v1/auth/codes", headers=admin.headers)

    assert response.status_code == 401
    assert await stored(app) == []


@pytest.mark.scenario("users > One-time sign-in codes > Creating device signed out")
async def test_a_code_created_during_a_sign_out_is_refused(
    client: AsyncClient, app: FastAPI
) -> None:
    admin = await setup_admin(client)
    assert (await client.get("/api/v1/me", headers=admin.headers)).status_code == 200

    async with app.state.sessionmaker() as session, session.begin():
        user_device = await session.scalar(select(UserDevice))
        await service._revoke(session, user_device, None)
        creating = asyncio.create_task(client.post("/api/v1/auth/codes", headers=admin.headers))
        done, _ = await asyncio.wait({creating}, timeout=0.3)
        # It waits for the sign-out to be committed.
        assert not done

    assert (await creating).status_code == 401
    assert await stored(app) == []


@pytest.mark.scenario("users > One-time sign-in codes > Creating device signed out")
async def test_a_sign_out_during_the_creation_deletes_the_code(
    client: AsyncClient, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = await setup_admin(client)
    written, release = asyncio.Event(), asyncio.Event()
    record = service._record_sign_in_code

    async def hold(*args, **kwargs) -> None:
        written.set()
        await release.wait()
        await record(*args, **kwargs)

    monkeypatch.setattr(service, "_record_sign_in_code", hold)
    creating = asyncio.create_task(client.post("/api/v1/auth/codes", headers=admin.headers))
    await written.wait()
    leaving = asyncio.create_task(client.post("/api/v1/auth/logout", headers=admin.headers))
    await asyncio.wait({leaving}, timeout=0.3)
    release.set()

    created = await creating
    assert (await leaving).status_code == 204
    assert created.status_code == 201
    monkeypatch.setattr(service, "_record_sign_in_code", record)
    assert await stored(app) == []
    rejected(await redeem(client, created.json()["code"]))


@pytest.mark.scenario("users > One-time sign-in codes > Code used twice or too late")
async def test_two_redemptions_at_once_sign_in_one_device(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = await setup_admin(client)
    code = await create_code(client, admin)
    signing_in, release = asyncio.Event(), asyncio.Event()
    sign_in = service._sign_in_on_device

    async def hold(*args, **kwargs):
        signing_in.set()
        await release.wait()
        return await sign_in(*args, **kwargs)

    monkeypatch.setattr(service, "_sign_in_on_device", hold)
    first = asyncio.create_task(redeem(client, code, "first"))
    await signing_in.wait()
    second = asyncio.create_task(redeem(client, code, "second"))
    done, _ = await asyncio.wait({second}, timeout=0.3)
    assert not done
    release.set()

    assert (await first).status_code == 200
    rejected(await second)
    devices = (await client.get("/api/v1/me/devices", headers=admin.headers)).json()["items"]
    assert sorted(item["name"] for item in devices) == ["Laptop", "first"]


async def test_creating_and_redeeming_are_audited_without_the_code(
    client: AsyncClient, app: FastAPI
) -> None:
    admin = await setup_admin(client)
    code = await create_code(client, admin)
    signed_in = (await redeem(client, code)).json()

    async with app.state.sessionmaker() as session:
        entries = (
            await session.scalars(
                select(AuditLog).where(AuditLog.entity_type == "sign_in_code").order_by(AuditLog.at)
            )
        ).all()

    assert [(entry.action, str(entry.user_id)) for entry in entries] == [
        ("create", admin.user["id"]),
        ("redeem", admin.user["id"]),
    ]
    assert json.loads(entries[1].diff_json) == {"device_id": [None, signed_in["device_id"]]}
    for entry in entries:
        assert code not in entry.diff_json
        assert service.hash_sign_in_code(code) not in entry.diff_json
