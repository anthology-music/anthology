"""CORS for the origins of the apps (change desktop-app, task 1.1)."""

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.responses import FileResponse
from httpx import ASGITransport, AsyncClient

from anthology.api.cors import ANDROID_ORIGIN, APP_ORIGINS, DESKTOP_ORIGINS
from tests.users_helpers import setup_admin

pytestmark = pytest.mark.usefixtures("clean_db")

FOREIGN = "https://foreign.example"
ALLOW_ORIGIN = "access-control-allow-origin"


def _preflight(origin: str, method: str = "GET") -> dict[str, str]:
    return {
        "Origin": origin,
        "Access-Control-Request-Method": method,
        "Access-Control-Request-Headers": "authorization,content-type",
    }


def test_the_origins_are_those_of_the_apps() -> None:
    assert DESKTOP_ORIGINS == ("tauri://localhost", "http://tauri.localhost")
    assert ANDROID_ORIGIN == "http://anthology.localhost"
    assert APP_ORIGINS == (*DESKTOP_ORIGINS, ANDROID_ORIGIN)


@pytest.mark.parametrize("origin", DESKTOP_ORIGINS)
@pytest.mark.scenario("users > Origins of the apps > Desktop app")
async def test_the_desktop_app_signs_in_and_reads_authorized_answers(
    client: AsyncClient, origin: str
) -> None:
    await _signs_in_and_reads(client, origin)


@pytest.mark.scenario("users > Origins of the apps > Android app")
async def test_the_android_app_signs_in_and_reads_authorized_answers(client: AsyncClient) -> None:
    await _signs_in_and_reads(client, ANDROID_ORIGIN)


async def _signs_in_and_reads(client: AsyncClient, origin: str) -> None:
    admin = await setup_admin(client)

    preflight = await client.options("/api/v1/auth/login", headers=_preflight(origin, "POST"))
    assert preflight.status_code == 200
    assert preflight.headers[ALLOW_ORIGIN] == origin
    assert preflight.headers["access-control-max-age"] == "86400"
    assert "access-control-allow-credentials" not in preflight.headers

    signed_in = await client.post(
        "/api/v1/auth/login",
        json={
            "username": "admin",
            "password": "correct horse battery",
            "device": {"name": "PC", "type": "desktop", "platform": "test"},
        },
        headers={"Origin": origin},
    )
    assert signed_in.status_code == 200
    assert signed_in.headers[ALLOW_ORIGIN] == origin

    preflight = await client.options("/api/v1/me", headers=_preflight(origin))
    assert preflight.status_code == 200
    assert "Authorization" in preflight.headers["access-control-allow-headers"]
    answer = await client.get("/api/v1/me", headers={**admin.headers, "Origin": origin})
    assert answer.status_code == 200
    assert answer.headers[ALLOW_ORIGIN] == origin
    assert "access-control-allow-credentials" not in answer.headers
    assert "access-control-expose-headers" not in answer.headers


@pytest.mark.scenario("users > Origins of the apps > Foreign website")
async def test_a_foreign_origin_may_not_read_answers(client: AsyncClient) -> None:
    admin = await setup_admin(client)

    preflight = await client.options("/api/v1/me", headers=_preflight(FOREIGN))
    assert preflight.status_code == 400
    assert ALLOW_ORIGIN not in preflight.headers

    for response in (
        await client.get("/api/v1/health", headers={"Origin": FOREIGN}),
        await client.get("/api/v1/me", headers={**admin.headers, "Origin": FOREIGN}),
        await client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": "wrong"},
            headers={"Origin": FOREIGN},
        ),
    ):
        assert ALLOW_ORIGIN not in response.headers


async def test_a_request_without_an_origin_is_answered_as_before(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health")

    assert response.status_code == 200
    assert ALLOW_ORIGIN not in response.headers


@pytest.mark.parametrize(("origin", "allowed"), [(APP_ORIGINS[0], True), (FOREIGN, False)])
async def test_unhandled_errors_carry_the_header_too(
    app: FastAPI, origin: str, allowed: bool
) -> None:
    @app.get("/test/broken")
    async def broken() -> None:
        raise RuntimeError("broken")

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/test/broken", headers={"Origin": origin})

    assert response.status_code == 500
    assert response.headers.get(ALLOW_ORIGIN) == (origin if allowed else None)


async def test_range_requests_are_not_touched(
    app: FastAPI, client: AsyncClient, tmp_path: Path
) -> None:
    content = bytes(range(256))
    file = tmp_path / "audio.bin"
    file.write_bytes(content)

    @app.get("/test/file")
    async def media() -> FileResponse:
        return FileResponse(file)

    response = await client.get(
        "/test/file", headers={"Origin": APP_ORIGINS[0], "Range": "bytes=100-199"}
    )

    assert response.status_code == 206
    assert response.content == content[100:200]
    assert response.headers["content-range"] == "bytes 100-199/256"
    assert response.headers[ALLOW_ORIGIN] == APP_ORIGINS[0]
