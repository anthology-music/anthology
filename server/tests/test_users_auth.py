"""Setup, sign-in, tokens, devices and settings (spec: users)."""

import asyncio
import uuid
from datetime import timedelta

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from anthology.core.security import hash_refresh_secret
from anthology.db.types import utcnow
from anthology.users.models import User, UserDevice
from tests.users_helpers import PASSWORD, Account, create_user, device, login, setup_admin

pytestmark = pytest.mark.usefixtures("clean_db")


# --- initial setup --------------------------------------------------------


async def test_first_start_requires_setup_and_creates_an_admin(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/setup")).json() == {"required": True}

    admin = await setup_admin(client)

    assert admin.user["role"] == "admin"
    assert (await client.get("/api/v1/me", headers=admin.headers)).json()["username"] == "admin"
    assert (await client.get("/api/v1/setup")).json() == {"required": False}


async def test_setup_after_the_first_account_is_rejected(client: AsyncClient) -> None:
    await setup_admin(client)

    response = await client.post(
        "/api/v1/setup",
        json={
            "username": "intruder",
            "display_name": "X",
            "password": PASSWORD,
            "device": device(),
        },
    )

    assert response.status_code == 409


async def test_only_one_of_two_concurrent_setups_succeeds(client: AsyncClient) -> None:
    def body(name: str) -> dict:
        return {"username": name, "display_name": name, "password": PASSWORD, "device": device()}

    responses = await asyncio.gather(
        client.post("/api/v1/setup", json=body("first")),
        client.post("/api/v1/setup", json=body("second")),
    )

    assert sorted(response.status_code for response in responses) == [201, 409]


# --- sign-in and tokens ---------------------------------------------------


async def test_sign_in_with_wrong_password_is_rejected(client: AsyncClient) -> None:
    await setup_admin(client)

    response = await client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "wrong password", "device": device()},
    )

    assert response.status_code == 401


async def test_user_name_is_case_insensitive(client: AsyncClient) -> None:
    await setup_admin(client, username="Lukas")

    account = await login(client, "LUKAS")

    assert account.user["username"] == "lukas"


async def test_refresh_rotates_the_refresh_token(client: AsyncClient) -> None:
    admin = await setup_admin(client)

    response = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": admin.refresh_token}
    )

    assert response.status_code == 200
    rotated = response.json()
    assert rotated["refresh_token"] != admin.refresh_token
    headers = {"Authorization": f"Bearer {rotated['access_token']}"}
    assert (await client.get("/api/v1/me", headers=headers)).status_code == 200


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


async def row(app: FastAPI, refresh_token: str) -> UserDevice:
    async with app.state.sessionmaker() as session:
        return await session.get_one(UserDevice, uuid.UUID(refresh_token.partition(".")[0]))


@pytest.mark.scenario("users > Refresh token rotation > Stolen refresh token")
async def test_a_replaced_token_is_refused_once_its_replacement_was_used(
    client: AsyncClient,
) -> None:
    admin = await setup_admin(client)
    first = await renewed(client, admin.refresh_token)
    second = await renewed(client, first.refresh_token)

    assert (await renew(client, admin.refresh_token)).status_code == 401

    await signed_out(client, first, second)


@pytest.mark.scenario("users > Refresh token rotation > Answer lost")
async def test_the_replaced_token_is_accepted_again_and_again_also_hours_later(
    app: FastAPI, client: AsyncClient
) -> None:
    admin = await setup_admin(client)
    lost = [await renewed(client, admin.refresh_token) for _ in range(2)]
    # Hours pass without a network: there is no time limit.
    hours_ago = utcnow() - timedelta(hours=6)
    async with app.state.sessionmaker() as session, session.begin():
        await session.execute(
            update(UserDevice).values(signed_in_at=hours_ago, last_used_at=hours_ago)
        )

    received = await renewed(client, admin.refresh_token)

    assert len({token.refresh_token for token in [admin, *lost, received]}) == 4
    assert (await client.get("/api/v1/me", headers=received.headers)).status_code == 200
    await renewed(client, received.refresh_token)


@pytest.mark.scenario("users > Refresh token rotation > Stolen token used before the answer")
async def test_the_unused_replacement_signs_the_device_out_after_the_replaced_token_was_used(
    client: AsyncClient,
) -> None:
    device_has = await setup_admin(client)
    thief_saw = device_has.refresh_token
    replacement = await renewed(client, device_has.refresh_token)
    thief = await renewed(client, thief_saw)

    assert (await renew(client, replacement.refresh_token)).status_code == 401

    await signed_out(client, replacement, thief)


async def test_only_the_latest_replacement_of_a_repeated_token_is_valid(
    client: AsyncClient,
) -> None:
    admin = await setup_admin(client)
    first = await renewed(client, admin.refresh_token)
    await renewed(client, admin.refresh_token)
    third = await renewed(client, admin.refresh_token)

    assert (await renew(client, first.refresh_token)).status_code == 401

    await signed_out(client, third)


# The application closed before it stored the answer: it never used anything of it, because a
# client stores first (client test of the same scenario), and starts with the token it had.
@pytest.mark.scenario(
    "users > Refresh token rotation > App ends while the new sign-in is being stored"
)
async def test_the_token_kept_by_an_app_that_ended_while_storing_still_signs_in(
    client: AsyncClient,
) -> None:
    kept = await setup_admin(client)
    await renewed(client, kept.refresh_token)

    at_next_start = await renewed(client, kept.refresh_token)

    assert (await client.get("/api/v1/me", headers=at_next_start.headers)).status_code == 200
    await renewed(client, at_next_start.refresh_token)


async def test_two_renewals_at_the_same_moment_follow_each_other(
    app: FastAPI, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = await setup_admin(client)
    read_user = AsyncSession.get

    async def slow(self, entity, *args, **kwargs):
        """Stay between reading the row and writing it, so that the renewals overlap."""
        if entity is User:
            await asyncio.sleep(0.2)
        return await read_user(self, entity, *args, **kwargs)

    monkeypatch.setattr(AsyncSession, "get", slow)
    answers = await asyncio.gather(
        renew(client, admin.refresh_token), renew(client, admin.refresh_token)
    )
    monkeypatch.undo()

    assert [answer.status_code for answer in answers] == [200, 200]
    stored = await row(app, admin.refresh_token)
    hashes = [
        hash_refresh_secret(answer.json()["refresh_token"].partition(".")[2]) for answer in answers
    ]
    assert stored.renewal == 2
    assert hashes.count(stored.refresh_token_hash) == 1
    assert stored.previous_refresh_token_hash == hash_refresh_secret(
        admin.refresh_token.partition(".")[2]
    )


async def test_the_replaced_token_is_refused_after_a_new_sign_in(
    app: FastAPI, client: AsyncClient
) -> None:
    admin = await setup_admin(client)
    await renewed(client, admin.refresh_token)

    again = await login(client, "admin", device_id=admin.device_id)

    assert (await row(app, again.refresh_token)).previous_refresh_token_hash is None
    assert (await renew(client, admin.refresh_token)).status_code == 401


async def test_the_replaced_token_is_refused_after_a_sign_in_by_code(
    app: FastAPI, client: AsyncClient
) -> None:
    admin = await setup_admin(client)
    await renewed(client, admin.refresh_token)
    code = (await client.post("/api/v1/auth/codes", headers=admin.headers)).json()["code"]

    response = await client.post(
        "/api/v1/auth/codes/redeem",
        json={"code": code, "device": device(device_id=admin.device_id)},
    )

    assert response.status_code == 200, response.text
    assert (await row(app, admin.refresh_token)).previous_refresh_token_hash is None
    assert (await renew(client, admin.refresh_token)).status_code == 401


async def test_the_replaced_token_is_refused_after_a_sign_out(
    app: FastAPI, client: AsyncClient
) -> None:
    admin = await setup_admin(client)
    await renewed(client, admin.refresh_token)

    assert (await client.post("/api/v1/auth/logout", headers=admin.headers)).status_code == 204

    assert (await row(app, admin.refresh_token)).previous_refresh_token_hash is None
    assert (await renew(client, admin.refresh_token)).status_code == 401


async def test_the_replaced_token_is_refused_after_a_password_change(
    app: FastAPI, client: AsyncClient
) -> None:
    admin = await setup_admin(client)
    phone = await login(client, "admin", name="Phone")
    await renewed(client, phone.refresh_token)

    response = await client.patch(
        "/api/v1/me",
        headers=admin.headers,
        json={"current_password": PASSWORD, "new_password": "a new password"},
    )

    assert response.status_code == 200
    assert (await row(app, phone.refresh_token)).previous_refresh_token_hash is None
    assert (await renew(client, phone.refresh_token)).status_code == 401


@pytest.mark.parametrize("token", ["", "garbage", "not-a-uuid.secret"])
async def test_malformed_refresh_tokens_are_rejected(client: AsyncClient, token: str) -> None:
    await setup_admin(client)

    response = await client.post("/api/v1/auth/refresh", json={"refresh_token": token or "x"})

    assert response.status_code in (401, 422)


async def test_requests_without_valid_token_are_rejected(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/me")).status_code == 401
    bad = {"Authorization": "Bearer garbage"}
    assert (await client.get("/api/v1/me", headers=bad)).status_code == 401


async def test_sign_out_rejects_the_still_valid_access_token(client: AsyncClient) -> None:
    admin = await setup_admin(client)

    assert (await client.post("/api/v1/auth/logout", headers=admin.headers)).status_code == 204

    assert (await client.get("/api/v1/me", headers=admin.headers)).status_code == 401


# --- one account per device -----------------------------------------------


async def test_second_account_on_the_same_device_signs_out_the_first(
    client: AsyncClient,
) -> None:
    admin = await setup_admin(client)
    await create_user(client, admin, "kid")

    kid = await login(client, "kid", device_id=admin.device_id)

    assert kid.device_id == admin.device_id
    assert (await client.get("/api/v1/me", headers=admin.headers)).status_code == 401
    assert (await client.get("/api/v1/me", headers=kid.headers)).status_code == 200


async def test_first_account_returns_to_its_device_settings(client: AsyncClient) -> None:
    admin = await setup_admin(client)
    await create_user(client, admin, "kid")
    put = await client.put(
        "/api/v1/me/device-settings",
        headers=admin.headers,
        json={"audio_bitrate": "128", "offline_limit_bytes": 1_000_000},
    )
    assert put.status_code == 200
    await login(client, "kid", device_id=admin.device_id)

    again = await login(client, "admin", device_id=admin.device_id)

    settings = (await client.get("/api/v1/me/device-settings", headers=again.headers)).json()
    assert settings["audio_bitrate"] == "128"
    assert settings["offline_limit_bytes"] == 1_000_000


# --- own devices and settings ---------------------------------------------


async def test_my_devices_lists_and_signs_out_devices(client: AsyncClient) -> None:
    admin = await setup_admin(client)
    phone = await login(client, "admin", name="Phone")

    devices = (await client.get("/api/v1/me/devices", headers=admin.headers)).json()
    assert {item["name"] for item in devices["items"]} == {"Laptop", "Phone"}
    assert [item["current"] for item in devices["items"] if item["name"] == "Laptop"] == [True]

    response = await client.delete(f"/api/v1/me/devices/{phone.device_id}", headers=admin.headers)

    assert response.status_code == 204
    assert (await client.get("/api/v1/me", headers=phone.headers)).status_code == 401
    devices = (await client.get("/api/v1/me/devices", headers=admin.headers)).json()
    assert [item["name"] for item in devices["items"]] == ["Laptop"]


async def test_my_devices_pages_with_keyset(client: AsyncClient) -> None:
    admin = await setup_admin(client)
    for index in range(3):
        await login(client, "admin", name=f"Device {index}")

    first = (await client.get("/api/v1/me/devices?limit=2", headers=admin.headers)).json()
    second = (
        await client.get(
            f"/api/v1/me/devices?limit=2&after={first['next_after']}", headers=admin.headers
        )
    ).json()

    names = [item["name"] for item in first["items"] + second["items"]]
    assert len(names) == 4
    assert len(set(names)) == 4
    assert second["next_after"] is None


async def test_user_settings_round_trip(client: AsyncClient) -> None:
    admin = await setup_admin(client)

    assert (await client.get("/api/v1/me/settings", headers=admin.headers)).json() == {
        "language": "de",
        "theme": "system",
    }
    response = await client.put(
        "/api/v1/me/settings", headers=admin.headers, json={"language": "en", "theme": "dark"}
    )

    assert response.status_code == 200
    assert (await client.get("/api/v1/me/settings", headers=admin.headers)).json() == {
        "language": "en",
        "theme": "dark",
    }


async def test_device_settings_are_per_device(client: AsyncClient) -> None:
    admin = await setup_admin(client)
    phone = await login(client, "admin", name="Phone")

    await client.put(
        "/api/v1/me/device-settings", headers=phone.headers, json={"audio_bitrate": "128"}
    )

    laptop = (await client.get("/api/v1/me/device-settings", headers=admin.headers)).json()
    mobile = (await client.get("/api/v1/me/device-settings", headers=phone.headers)).json()
    assert laptop["audio_bitrate"] == "original"
    assert mobile["audio_bitrate"] == "128"


async def test_changing_own_password_signs_out_other_devices(client: AsyncClient) -> None:
    admin = await setup_admin(client)
    phone = await login(client, "admin", name="Phone")

    wrong = await client.patch(
        "/api/v1/me",
        headers=admin.headers,
        json={"current_password": "wrong", "new_password": "a new password"},
    )
    assert wrong.status_code == 401

    response = await client.patch(
        "/api/v1/me",
        headers=admin.headers,
        json={"current_password": PASSWORD, "new_password": "a new password"},
    )

    assert response.status_code == 200
    assert (await client.get("/api/v1/me", headers=admin.headers)).status_code == 200
    assert (await client.get("/api/v1/me", headers=phone.headers)).status_code == 401
    await login(client, "admin", password="a new password")
