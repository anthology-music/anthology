"""Helpers for tests of offline content: a generated library, marks, and an FFmpeg that
finishes only when the test lets it."""

import asyncio
import sys
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select, update

from anthology.library.models import AudioFile, Track
from anthology.transcoding import service as transcoding
from anthology.users.models import Device
from tests.library_helpers import album
from tests.users_helpers import PASSWORD, Account
from tests.ws_helpers import ws_connect

API = "/api/v1"
MARKS = f"{API}/offline/marks"
FILES = f"{API}/offline/files"

# Writes its output once the gate file exists; every start appends its target to the log.
_FFMPEG = """
import os, sys, time
target, gate, log = sys.argv[1:]
with open(log, "a") as started:
    started.write(target + "\\n")
while not os.path.exists(gate):
    time.sleep(0.02)
with open(target, "wb") as output:
    output.write(b"generated" * 100)
"""


@dataclass
class FakeFfmpeg:
    gate: Path
    log: Path

    def started(self) -> list[str]:
        """The sources of the runs so far, in the order they started."""
        if not self.log.is_file():
            return []
        return self.log.read_text().splitlines()

    def finish(self) -> None:
        self.gate.touch()


def fake_ffmpeg(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeFfmpeg:
    fake = FakeFfmpeg(tmp_path / "gate", tmp_path / "started.log")
    sources = tmp_path / "sources.log"

    def arguments(_ffmpeg, source, target, _variant, _rate) -> list[str]:
        with sources.open("a") as log:
            log.write(source + "\n")
        return [sys.executable, "-c", _FFMPEG, target, str(fake.gate), str(fake.log)]

    monkeypatch.setattr(transcoding, "ffmpeg_args", arguments)
    fake.sources = lambda: sources.read_text().splitlines() if sources.is_file() else []
    return fake


async def eventually(condition: Callable[[], Any], wait: float = 10) -> None:
    async with asyncio.timeout(wait):
        while not condition():  # noqa: ASYNC110  (the condition is another process)
            await asyncio.sleep(0.02)


async def library(app: FastAPI, tmp_path: Path) -> dict[str, Any]:
    """Two albums whose originals are generated files (their bytes are not audio)."""
    async with app.state.sessionmaker() as session, session.begin():
        polarnacht, tracks = await album(
            session, "Nordlicht", "Polarnacht", ["Eisfeld", "Treibeis", "Driftlinie"]
        )
        bergwind, others = await album(session, "Öhler", "Bergwind", ["Abendrot", "Zauber"])
        files = {audio.recording_id: audio for audio in await session.scalars(select(AudioFile))}
        originals = {}
        for track in [*tracks, *others]:
            path = tmp_path / f"{track.id}.flac"
            path.write_bytes(str(track.id).encode())
            audio = files[track.recording_id]
            audio.path, audio.size_bytes = str(path), path.stat().st_size
            originals[track.id] = audio.id
    return {
        "polarnacht": polarnacht,
        "tracks": tracks,
        "bergwind": bergwind,
        "others": others,
        "originals": originals,
    }


async def sign_in(client: AsyncClient, username: str, kind: str = "desktop") -> Account:
    """A further device of an account, of one device type."""
    response = await client.post(
        f"{API}/auth/login",
        json={
            "username": username,
            "password": PASSWORD,
            "device": {"name": kind, "type": kind, "platform": "linux"},
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()
    return Account(data["access_token"], data["refresh_token"], data["device_id"], data["user"])


async def playable(app: FastAPI, account: Account, formats: list[str]) -> None:
    async with app.state.sessionmaker() as session, session.begin():
        await session.execute(
            update(Device)
            .where(Device.id == uuid.UUID(account.device_id))
            .values(supported_formats=formats)
        )


async def bitrates(client: AsyncClient, account: Account, streaming: str, offline: str | None):
    url = f"{API}/me/device-settings"
    settings = (await client.get(url, headers=account.headers)).json()
    settings |= {"audio_bitrate": streaming, "offline_bitrate": offline}
    response = await client.put(url, headers=account.headers, json=settings)
    assert response.status_code == 200, response.text
    return response.json()


async def marks(app: FastAPI, account: Account) -> list[dict[str, Any]]:
    async with ws_connect(app) as ws:
        await ws.hello(account.access_token)
        meta = await ws.subscribe("m", "offline.marks")
        total = meta["data"]["total"]
        return await ws.rows("m", total) if total else []


async def mark(client: AsyncClient, account: Account, kind: str, target: object) -> None:
    response = await client.put(f"{MARKS}/{kind}/{target}", headers=account.headers)
    assert response.status_code == 204, response.text


async def mark_tracks(
    client: AsyncClient, account: Account, kind: str, target: object, **params: Any
) -> dict[str, Any]:
    response = await client.get(
        f"{MARKS}/{kind}/{target}/tracks", headers=account.headers, params=params
    )
    assert response.status_code == 200, response.text
    return response.json()


async def playlist(
    client: AsyncClient,
    account: Account,
    name: str,
    tracks: list[Track],
    visibility: str = "private",
) -> str:
    created = await client.post(
        f"{API}/playlists",
        headers=account.headers,
        json={"name": name, "visibility": visibility},
    )
    assert created.status_code == 201, created.text
    playlist_id = created.json()["id"]
    if tracks:
        added = await client.post(
            f"{API}/playlists/{playlist_id}/entries",
            headers=account.headers,
            json={"ids": [str(track.id) for track in tracks]},
        )
        assert added.status_code == 200, added.text
    return playlist_id
