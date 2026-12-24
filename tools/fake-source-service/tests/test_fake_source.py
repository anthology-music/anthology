"""Every endpoint of the fake source service (the reference of interface v1)."""

import asyncio
import shutil
from pathlib import Path

import httpx
import pytest

from anthology_fake_source.app import Settings, create_app


def client(**settings) -> httpx.AsyncClient:
    app = create_app(Settings(delay=0.01, **settings))
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://fake")


async def wait_done(service: httpx.AsyncClient, task_id: str) -> dict:
    for _ in range(500):
        task = (await service.get(f"/v1/tasks/{task_id}")).json()
        if task["state"] in ("done", "failed"):
            return task
        await asyncio.sleep(0.02)
    raise AssertionError("task did not finish")


async def test_info_and_health() -> None:
    async with client() as service:
        info = (await service.get("/v1/info")).json()
        health = (await service.get("/v1/health")).json()

    assert info["interface"] == 1 and info["source"] == "fake" and info["login"] is None
    assert info["capabilities"]["video"] is False
    assert health == {
        "ok": True,
        "version": "0.1.0",
        "logged_in": None,
        "rate_limited_until": None,
        "message": None,
    }


async def test_login() -> None:
    async with client(login="anna:geheim") as service:
        before = await service.post("/v1/search", json={"query": "polar"})
        wrong = await service.post(
            "/v1/login", json={"fields": {"username": "anna", "password": "x"}}
        )
        right = await service.post(
            "/v1/login", json={"fields": {"username": "anna", "password": "geheim"}}
        )
        health = (await service.get("/v1/health")).json()
        info = (await service.get("/v1/info")).json()

    assert before.status_code == 401 and before.json()["error"] == "login_required"
    assert wrong.status_code == 401 and wrong.json()["error"] == "login_failed"
    assert right.json() == {"logged_in": True, "message": None}
    assert health["logged_in"] is True
    assert [field["name"] for field in info["login"]["fields"]] == ["username", "password"]


async def test_device_login(tmp_path: Path) -> None:
    session = tmp_path / "session"
    async with client(device_login=True, session_file=session) as service:
        info = (await service.get("/v1/info")).json()
        by_fields = await service.post("/v1/login", json={"fields": {}})
        nothing = (await service.get("/v1/login/device")).json()
        started = (await service.post("/v1/login/device")).json()
        again = (await service.post("/v1/login/device")).json()
        await service.post("/test/device-login", json={"outcome": "denied"})
        denied = (await service.get("/v1/login/device")).json()
        restarted = (await service.post("/v1/login/device")).json()
        cancelled = await service.delete("/v1/login/device")
        none = (await service.get("/v1/login/device")).json()
        await service.post("/v1/login/device")
        await service.post("/test/device-login", json={"outcome": "done"})
        done = (await service.get("/v1/login/device")).json()
        health = (await service.get("/v1/health")).json()

    assert info["login"] == {"method": "device", "fields": []}
    assert by_fields.status_code == 422 and by_fields.json()["error"] == "invalid_request"
    assert nothing["state"] == "none"
    assert started["state"] == "pending" and started == again
    assert started["verification_url"].startswith("https://")
    assert denied["state"] == "denied" and denied["verification_url"] is None
    assert restarted["user_code"] != started["user_code"]
    assert cancelled.status_code == 204 and none["state"] == "none"
    assert done["state"] == "done" and health["logged_in"] is True

    # The session outlives the process until the logout.
    async with client(device_login=True, session_file=session) as service:
        kept = (await service.get("/v1/health")).json()
        logout = await service.post("/v1/logout")
        after = (await service.get("/v1/health")).json()
    assert kept["logged_in"] is True
    assert logout.status_code == 204 and after["logged_in"] is False
    assert not session.exists()


async def test_no_device_login_for_fields_and_logout() -> None:
    async with client(login="anna:geheim") as service:
        started = await service.post("/v1/login/device")
        await service.post("/v1/login", json={"fields": {"username": "anna", "password": "geheim"}})
        await service.post("/v1/logout")
        health = (await service.get("/v1/health")).json()

    assert started.status_code == 404 and started.json()["error"] == "not_found"
    assert health["logged_in"] is False


@pytest.mark.parametrize("method", ["fields", "device"])
async def test_a_session_that_cannot_be_deleted(tmp_path: Path, method: str) -> None:
    session = tmp_path / "session"
    options = (
        {"device_login": True, "session_file": session}
        if method == "device"
        else {"login": "anna:geheim"}
    )
    async with client(**options) as service:
        await service.post("/test/session-storage", json={"writable": False})
        nothing = await service.post("/v1/logout")
        if method == "device":
            await service.post("/v1/login/device")
            await service.post("/test/device-login", json={"outcome": "done"})
            await service.post("/v1/login/device")
        else:
            fields = {"username": "anna", "password": "geheim"}
            await service.post("/v1/login", json={"fields": fields})
        failed = await service.post("/v1/logout")
        repeated = await service.post("/v1/logout")
        health = (await service.get("/v1/health")).json()
        if method == "device":
            pending = (await service.get("/v1/login/device")).json()
            assert pending["state"] == "none" and session.exists()
        await service.post("/test/session-storage", json={"writable": True})
        deleted = await service.post("/v1/logout")
        await service.post("/test/session-storage", json={"writable": False})
        again = await service.post("/v1/logout")

    assert nothing.status_code == 204
    for answer in (failed, repeated):
        assert answer.status_code == 500 and answer.json()["error"] == "logout_incomplete"
    assert health["logged_in"] is False
    assert deleted.status_code == again.status_code == 204 and not session.exists()


async def test_a_left_over_session_is_loaded_again(tmp_path: Path) -> None:
    session = tmp_path / "session"
    session.touch()
    async with client(device_login=True, session_file=session) as service:
        await service.post("/test/session-storage", json={"writable": False})
        failed = await service.post("/v1/logout")
    async with client(device_login=True, session_file=session) as service:
        health = (await service.get("/v1/health")).json()
        deleted = await service.post("/v1/logout")

    assert failed.status_code == 500 and health["logged_in"] is True
    assert deleted.status_code == 204 and not session.exists()


async def wait_reason(service: httpx.AsyncClient, task_id: str, reason: str) -> dict:
    for _ in range(500):
        task = (await service.get(f"/v1/tasks/{task_id}")).json()
        if task["waiting_reason"] == reason:
            return task
        await asyncio.sleep(0.02)
    raise AssertionError(f"task does not wait for {reason}")


async def test_a_device_login_that_cannot_start() -> None:
    async with client(device_login=True) as service:
        await service.post("/test/provider", json={"reachable": False})
        failed = await service.post("/v1/login/device")
        await service.post("/test/provider", json={"reachable": True})
        started = (await service.post("/v1/login/device")).json()

    assert failed.status_code == 200 and failed.json()["state"] == "failed"
    assert failed.json()["message"] == "provider unreachable"
    assert failed.json()["verification_url"] is None and started["state"] == "pending"


async def test_tasks_wait_while_logged_out_and_can_be_cancelled(tmp_path: Path) -> None:
    fields = {"fields": {"username": "anna", "password": "geheim"}}
    order = {"tracks": ["track:201", "track:202"], "target": str(tmp_path / "order")}
    async with client(login="anna:geheim", ffmpeg="no-ffmpeg-here") as service:
        refused = await service.post("/v1/download", json=order)
        await service.post("/v1/login", json=fields)
        await service.post("/test/rate-limit", json={"seconds": 0.3})
        task_id = (await service.post("/v1/download", json=order)).json()["task_id"]
        limited = (await service.get(f"/v1/tasks/{task_id}")).json()
        await service.post("/v1/logout")
        waiting = await wait_reason(service, task_id, "login_required")
        await asyncio.sleep(0.4)
        still = (await service.get(f"/v1/tasks/{task_id}")).json()
        await service.post("/v1/login", json=fields)
        done = await wait_done(service, task_id)
        other = (await service.post("/v1/download", json=order)).json()["task_id"]
        cancelled = await service.delete(f"/v1/tasks/{other}")
        gone = await service.get(f"/v1/tasks/{other}")
        unknown = await service.delete("/v1/tasks/nothing")

    assert refused.status_code == 401 and refused.json()["error"] == "login_required"
    assert limited["waiting_reason"] == "rate_limited"
    assert waiting["waiting_reason"] == still["waiting_reason"] == "login_required"
    assert done["state"] == "done" and done["waiting_reason"] is None
    assert cancelled.status_code == 204
    # A cancelled task stays readable.
    assert gone.json()["state"] == "failed" and unknown.status_code == 404


async def test_held_tasks_write_no_further_track(tmp_path: Path) -> None:
    order = {"tracks": ["track:201", "track:202"], "target": str(tmp_path / "order")}
    async with client(ffmpeg="no-ffmpeg-here") as service:
        await service.post("/test/hold", json={"after": 0})
        task_id = (await service.post("/v1/download", json=order)).json()["task_id"]
        await asyncio.sleep(0.3)
        held = (await service.get(f"/v1/tasks/{task_id}")).json()
        await service.post("/test/hold", json={"after": None})
        done = await wait_done(service, task_id)

    assert [item["state"] for item in held["items"]] == ["running", "queued"]
    assert done["state"] == "done"


async def test_search_and_resolve() -> None:
    async with client() as service:
        found = (await service.post("/v1/search", json={"query": "polar", "page_size": 2})).json()
        second = (
            await service.post("/v1/search", json={"query": "polar", "page": 2, "page_size": 2})
        ).json()
        by_link = (
            await service.post("/v1/resolve", json={"url": "https://fake.example/album/1"})
        ).json()
        by_ref = (await service.post("/v1/resolve", json={"ref": "track:102"})).json()
        foreign = await service.post("/v1/resolve", json={"url": "https://elsewhere/album/1"})
        unknown = await service.post("/v1/resolve", json={"ref": "album:99"})

    assert [result["ref"] for result in found["results"]] == ["album:1", "track:101"]
    assert found["next_page"] == 2 and second["next_page"] is None
    assert [track["title"] for track in by_link["tracks"]] == ["Eisfeld", "Treibeis", "Driftlinie"]
    assert by_link["tracks"][0]["isrc"] == "DEA012400001"
    assert by_ref["item"]["kind"] == "track" and by_ref["tracks"][0]["title"] == "Treibeis"
    assert foreign.status_code == 422 and foreign.json()["error"] == "unsupported_link"
    assert unknown.status_code == 404


async def test_download_with_rate_limit(tmp_path: Path) -> None:
    async with client(ffmpeg="no-ffmpeg-here") as service:
        await service.post("/test/rate-limit", json={"seconds": 0.3})
        started = await service.post(
            "/v1/download",
            json={"tracks": ["track:201", "track:202"], "target": str(tmp_path / "order")},
        )
        task_id = started.json()["task_id"]
        waiting = (await service.get(f"/v1/tasks/{task_id}")).json()
        done = await wait_done(service, task_id)
        invalid = await service.post("/v1/download", json={"tracks": ["track:999"], "target": "/x"})

    assert started.status_code == 202
    assert waiting["state"] == "waiting" and waiting["waiting_until"]
    assert done["state"] == "done"
    assert [item["file"] for item in done["items"]] == ["01 Abendrot.wav", "02 Zauber.wav"]
    assert (tmp_path / "order" / "01 Abendrot.wav").stat().st_size > 1000
    assert not list((tmp_path / "order").glob(".*"))  # no temporary file stays
    assert invalid.status_code == 422


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs FFmpeg for FLAC output")
async def test_download_writes_tagged_flac(tmp_path: Path) -> None:
    async with client() as service:
        started = await service.post(
            "/v1/download", json={"tracks": ["track:101"], "target": str(tmp_path)}
        )
        done = await wait_done(service, started.json()["task_id"])

    assert done["items"][0]["file"] == "01 Eisfeld.flac"
    assert (tmp_path / "01 Eisfeld.flac").read_bytes()[:4] == b"fLaC"
