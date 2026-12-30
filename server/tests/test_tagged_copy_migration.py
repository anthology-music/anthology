"""Migration 0035 has the tagged copies of transcodes written anew (change android-app 1.5b)."""

import os
from pathlib import Path

import pytest
from fastapi import FastAPI
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from anthology.core.config import Settings
from anthology.db.migrations import downgrade, upgrade
from anthology.library.models import AudioFile, AudioFormat
from anthology.transcoding.models import CacheStatus, TranscodeCacheEntry
from anthology.transcoding.service import STALE
from tests.test_transcoding_tags import FakeTagger, _library, _transcode

pytestmark = pytest.mark.usefixtures("clean_db")


async def entries(app: FastAPI) -> dict:
    async with app.state.sessionmaker() as session:
        return {entry.id: entry for entry in await session.scalars(select(TranscodeCacheEntry))}


async def change(app: FastAPI, entry_id, **values) -> None:
    async with app.state.sessionmaker() as session, session.begin():
        await session.execute(
            update(TranscodeCacheEntry).where(TranscodeCacheEntry.id == entry_id).values(**values)
        )


async def test_tagged_copies_of_transcodes_are_written_anew(
    app: FastAPI, settings: Settings, engine: AsyncEngine, tmp_path: Path
) -> None:
    data = await _library(app, tmp_path)
    transcoder = app.state.transcoder
    transcoder.tagger = tagger = FakeTagger()
    transcode = await _transcode(app, data["original"])
    asked_again = await transcoder.tagged(transcode, data["track"].id)
    never_again = await transcoder.tagged(transcode, data["sampler"].id)
    async with app.state.sessionmaker() as session:
        original = await session.get_one(AudioFile, data["original"])
    # An original in a format of the transcodes: only the variant tells its copy apart.
    original.format = AudioFormat.ALAC
    of_original = await transcoder.original_copy(original, data["track"].id)
    running = await transcoder.original_copy(original, data["sampler"].id)
    # Stands for a copy of a transcode that is being written while the server is updated.
    await change(
        app,
        running.id,
        status=CacheStatus.RUNNING,
        variant_key=never_again.variant_key.replace("aac-128", "alac"),
    )
    assert of_original.format == "alac" and of_original.bitrate_kbps is None

    await downgrade(engine, settings, "0034")
    await upgrade(engine, settings, "head")

    after = await entries(app)
    for stale in (asked_again, never_again):
        assert (after[stale.id].status, after[stale.id].created_at) == (CacheStatus.FAILED, STALE)
    assert after[transcode.id].status == CacheStatus.READY
    assert after[of_original.id].status == CacheStatus.READY
    assert after[running.id].status == CacheStatus.RUNNING

    old_file = transcoder.file(asked_again)
    os.utime(old_file, (0, 0))  # written long ago
    written = len(tagger.copies)
    anew = await transcoder.tagged(transcode, data["track"].id)  # sweeps after writing

    assert len(tagger.copies) == written + 1
    assert anew.id != asked_again.id and anew.status == CacheStatus.READY
    assert transcoder.file(anew).is_file()
    left = await entries(app)
    assert asked_again.id not in left and never_again.id not in left
    assert not old_file.exists() and not transcoder.file(never_again).exists()
    assert transcoder.file(transcode).is_file() and transcoder.file(of_original).is_file()
