"""The access of the Android app's downloads (spec: offline, Access of the downloads)."""

import uuid
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import update

from anthology.users.models import Device
from tests.offline_helpers import library, sign_in
from tests.player_helpers import API, ticket_of
from tests.users_helpers import create_user, setup_admin

pytestmark = pytest.mark.usefixtures("clean_db")

TICKET = f"{API}/offline/ticket"
DOWNLOADS = f"{API}/offline/downloads"


async def _ticket(client: AsyncClient, account) -> str:
    response = await client.post(TICKET, headers=account.headers)
    assert response.status_code == 200, response.text
    return response.json()["ticket"]


def _header(ticket: str) -> dict[str, str]:
    return {"Anthology-Download-Ticket": ticket}


async def _setup(app: FastAPI, client: AsyncClient, tmp_path: Path):
    admin = await setup_admin(client)
    await create_user(client, admin, "kid")
    kid = await sign_in(client, "kid", "mobile")
    data = await library(app, tmp_path)
    async with app.state.sessionmaker() as session, session.begin():
        await session.execute(update(Device).values(supported_formats=["flac"]))
    return admin, kid, [str(track.id) for track in data["tracks"]]


async def test_the_downloads_get_files_a_grant_and_the_next_ticket(
    app: FastAPI, client: AsyncClient, tmp_path: Path
) -> None:
    _admin, kid, tracks = await _setup(app, client, tmp_path)
    ticket = await _ticket(client, kid)

    response = await client.post(DOWNLOADS, headers=_header(ticket), json={"track_ids": tracks})
    same = await client.post(
        f"{API}/offline/files", headers=kid.headers, json={"track_ids": tracks}
    )

    assert response.status_code == 200, response.text
    answer = response.json()
    assert [file["status"] for file in answer["files"]] == ["ready"] * 3
    assert [(f["track_id"], f["file_key"]) for f in answer["files"]] == [
        (f["track_id"], f["file_key"]) for f in same.json()
    ]
    url = urlsplit(answer["files"][0]["url"])
    assert (await client.get(url.path, params=dict(parse_qsl(url.query)))).status_code == 200
    grant = answer["images"]
    app.state.media_signer.verify(grant["prefix"], grant["params"])
    assert answer["ticket"]
    # Renewed by every use: the next one works as well, also without tracks.
    empty = await client.post(DOWNLOADS, headers=_header(answer["ticket"]), json={"track_ids": []})
    assert empty.status_code == 200 and empty.json()["files"] == [] and empty.json()["images"]
    too_many = await client.post(
        DOWNLOADS, headers=_header(ticket), json={"track_ids": [str(uuid.uuid4())] * 4}
    )
    assert too_many.status_code == 422


@pytest.mark.scenario("offline > Access of the downloads > Nothing but downloads")
async def test_the_access_of_the_downloads_and_of_the_player_open_only_their_own(
    app: FastAPI, client: AsyncClient, tmp_path: Path
) -> None:
    _admin, kid, tracks = await _setup(app, client, tmp_path)
    download = await _ticket(client, kid)
    player = await ticket_of(client, kid)
    body = {"track_ids": tracks[:1]}
    media = dict(parse_qsl(download))

    refused = []
    for method, path, sent in [
        ("GET", "/me", None),
        ("POST", "/offline/ticket", None),
        ("POST", "/offline/files", body),
        ("POST", "/playback/player-ticket", None),
        ("POST", "/playback/progress", {}),
        ("GET", "/playback/player/queue", None),
        ("POST", "/playback/player/return", {"now": "2027-01-01T10:00:00Z"}),
        ("POST", "/covers/grant", None),
    ]:
        for headers in (
            _header(download),
            {"Anthology-Player-Ticket": download},
            {"Authorization": f"Bearer {download}"},
        ):
            response = await client.request(method, f"{API}{path}", headers=headers, json=sent)
            refused.append(response.status_code)
    for headers in (_header(player), {"Anthology-Player-Ticket": player}, kid.headers, {}):
        response = await client.post(DOWNLOADS, headers=headers, json=body)
        refused.append(response.status_code)
    image = await client.get(f"{API}/media/images/{uuid.uuid4()}/64", params=media)

    assert set(refused) <= {401, 422}, refused
    assert image.status_code == 403
    # The 422 are bodies that were never looked at with an access: none of them was carried out.
    assert (await client.post(DOWNLOADS, headers=_header(download), json=body)).status_code == 200


@pytest.mark.parametrize("revoke", ["logout", "blocked"])
@pytest.mark.scenario("offline > Access of the downloads > Signed out during a download")
async def test_no_file_is_prepared_after_the_sign_in_ended(
    app: FastAPI, client: AsyncClient, tmp_path: Path, revoke: str
) -> None:
    admin, kid, tracks = await _setup(app, client, tmp_path)
    ticket = await _ticket(client, kid)
    first = await client.post(DOWNLOADS, headers=_header(ticket), json={"track_ids": tracks[:1]})

    if revoke == "logout":
        await client.post(f"{API}/auth/logout", headers=kid.headers)
    else:
        user_id = (await client.get(f"{API}/me", headers=kid.headers)).json()["id"]
        await client.patch(f"{API}/users/{user_id}", headers=admin.headers, json={"active": False})
    after = await client.post(DOWNLOADS, headers=_header(ticket), json={"track_ids": tracks[1:2]})

    assert first.status_code == 200
    assert after.status_code == 401 and after.json() == {"detail": "revoked"}


@pytest.mark.scenario("users > Settings per user and device > Stored music or best quality")
async def test_preferring_stored_music_is_on_and_set_per_device(
    app: FastAPI, client: AsyncClient
) -> None:
    admin = await setup_admin(client)
    await create_user(client, admin, "kid")
    phone = await sign_in(client, "kid", "mobile")
    computer = await sign_in(client, "kid", "desktop")
    url = f"{API}/me/device-settings"

    default = (await client.get(url, headers=phone.headers)).json()
    await client.put(url, headers=computer.headers, json={**default, "prefer_offline": False})

    assert default["prefer_offline"] is True
    assert (await client.get(url, headers=phone.headers)).json()["prefer_offline"] is True
    assert (await client.get(url, headers=computer.headers)).json()["prefer_offline"] is False
