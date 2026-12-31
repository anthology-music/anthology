"""Tags in fragmented MP4, as the server's transcodes are: the index of the fragments has to
point to them after the boxes in front of them have grown or shrunk."""

import logging
import struct
import subprocess
from pathlib import Path

import pytest

from tagger.formats import mp4
from tagger.formats.fragments import FragmentIndex
from tests.conftest import Volumes, read, write

# The server's flags for its transcodes (anthology.transcoding.service.ffmpeg_args).
FRAGMENTED = "+frag_keyframe+empty_moov+default_base_moof"
# Far more than the padding that mutagen keeps, so that the fragments really move.
LONG = "tone " * 40_000


def transcode(target: Path, *, tracks: int = 1, flags: str = FRAGMENTED) -> Path:
    inputs, maps = [], []
    for number in range(tracks):
        source = f"sine=frequency={440 + 110 * number}:duration=5"
        inputs += ["-f", "lavfi", "-i", source]
        maps += ["-map", f"{number}:a"]
    subprocess.run(
        [
            "ffmpeg", "-nostdin", "-loglevel", "error", "-y", *inputs, *maps,
            "-c:a", "aac", "-b:a", "128k",
            "-f", "mp4", "-movflags", flags, "-frag_duration", "1000000", str(target),
        ],
        check=True,
    )  # fmt: skip
    return target


@pytest.fixture(scope="session")
def fragmented(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    directory = tmp_path_factory.mktemp("fragmented")
    return {
        "one": transcode(directory / "one.m4a"),
        "two": transcode(directory / "two.m4a", tracks=2),
        "no_index": transcode(directory / "no-index.m4a", flags=FRAGMENTED + "+skip_trailer"),
    }


# --- reading a file -----------------------------------------------------------------------------


def boxes(data: bytes, start: int = 0, end: int | None = None):
    """Type, position, size of every box between ``start`` and ``end`` (32-bit sizes)."""
    end = len(data) if end is None else end
    while start < end:
        size, kind = struct.unpack(">I4s", data[start : start + 8])
        assert size >= 8
        yield kind, start, size
        start += size


def moofs(data: bytes) -> list[int]:
    return [position for kind, position, _ in boxes(data) if kind == b"moof"]


def index(data: bytes) -> bytes:
    [(position, size)] = [(p, s) for kind, p, s in boxes(data) if kind == b"mfra"]
    return data[position : position + size]


def tracks(data: bytes) -> list[dict]:
    """Version, field lengths and entries of every `tfra`."""
    mfra = index(data)
    found = []
    for kind, position, _ in boxes(mfra, 8):
        if kind != b"tfra":
            continue
        version = mfra[position + 8]
        lengths, count = struct.unpack(">II", mfra[position + 16 : position + 24])
        width = 8 if version else 4
        sizes = [((lengths >> shift) & 3) + 1 for shift in (4, 2, 0)]
        entries, at = [], position + 24
        for _ in range(count):
            time = int.from_bytes(mfra[at : at + width], "big")
            moof = int.from_bytes(mfra[at + width : at + 2 * width], "big")
            rest = mfra[at + 2 * width : at + 2 * width + sum(sizes)]
            entries.append((time, moof, rest))
            at += 2 * width + sum(sizes)
        found.append({"version": version, "lengths": lengths, "entries": entries})
    return found


def pointed_at(data: bytes) -> list[list[tuple[int, int, bytes]]]:
    """Per track, time, number of the fragment and trailing fields of every entry. Fails if an
    entry does not point to the start of a fragment."""
    positions = moofs(data)
    return [
        [(time, positions.index(moof), rest) for time, moof, rest in track["entries"]]
        for track in tracks(data)
    ]


# --- building other indexes ---------------------------------------------------------------------


def box(kind: bytes, content: bytes) -> bytes:
    return struct.pack(">I4s", 8 + len(content), kind) + content


def as_version_0(path: Path) -> None:
    """Rewrite FFmpeg's index (version 1) as version 0, with trailing fields of 2, 3 and 4
    bytes."""
    data = path.read_bytes()
    lengths = (1 << 4) | (2 << 2) | 3
    content = b""
    for number, track in enumerate(tracks(data), start=1):
        records = b"".join(
            struct.pack(">II", time, moof)
            + (1).to_bytes(2, "big")
            + (1).to_bytes(3, "big")
            + (1).to_bytes(4, "big")
            for time, moof, _ in track["entries"]
        )
        header = struct.pack(">IIII", 0, number, lengths, len(track["entries"]))
        content += box(b"tfra", header + records)
    size = 8 + len(content) + 16
    content += box(b"mfro", struct.pack(">II", 0, size))
    old = index(data)
    path.write_bytes(data[: -len(old)] + box(b"mfra", content))


def tagged(target: Path, volumes: Volumes) -> dict:
    cover = volumes.staging / "front.jpg"
    return {"path": str(target), "tags": {"comment": LONG}, "images": [{"path": str(cover)}]}


# --- tests --------------------------------------------------------------------------------------


@pytest.mark.scenario("tagging > Read-only tagged copies > Fragmented MP4 with an index")
def test_a_tagged_copy_keeps_the_index(client, volumes, fragmented) -> None:
    source = volumes.put(fragmented["one"])
    target = volumes.cache / "tagged" / "one.m4a"
    before = source.read_bytes()
    assert len(moofs(before)) > 3 and len(pointed_at(before)[0]) > 3

    response = client.post(
        "/v1/tags/copy",
        json={
            "files": [
                {
                    "source": str(source),
                    "target": str(target),
                    "tags": {"title": "Eisfeld", "comment": LONG},
                    "images": [{"path": str(volumes.staging / "front.jpg")}],
                }
            ]
        },
    )

    assert response.json()["results"][0]["ok"], response.text
    after = target.read_bytes()
    assert moofs(after)[0] > moofs(before)[0]
    assert pointed_at(after) == pointed_at(before)
    # The offset at the end of the file that leads to the index stays right.
    assert int.from_bytes(after[-4:], "big") == len(index(after))


@pytest.mark.parametrize("mode", ["atomic", "in_place"])
def test_writing_twice_moves_the_index_along(client, volumes, fragmented, mode) -> None:
    target = volumes.put(fragmented["one"])
    original = target.read_bytes()

    [grown] = write(client, mode, tagged(target, volumes))
    longer = target.read_bytes()
    [shrunk] = write(
        client, mode, {"path": str(target), "tags": {"comment": "short"}, "images": []}
    )
    shorter = target.read_bytes()

    assert grown["ok"] and shrunk["ok"]
    assert moofs(longer)[0] > moofs(original)[0]
    assert moofs(shorter)[0] < moofs(longer)[0]
    assert pointed_at(longer) == pointed_at(original)
    assert pointed_at(shorter) == pointed_at(original)


@pytest.mark.parametrize("version", [0, 1])
def test_both_versions_of_the_index(client, volumes, fragmented, version) -> None:
    target = volumes.put(fragmented["one"])
    if version == 0:
        as_version_0(target)
    before = target.read_bytes()
    assert [track["version"] for track in tracks(before)] == [version]

    [result] = write(client, "atomic", tagged(target, volumes))

    after = target.read_bytes()
    assert result["ok"], result
    assert moofs(after)[0] > moofs(before)[0]
    assert pointed_at(after) == pointed_at(before)
    assert len(index(after)) == len(index(before))


@pytest.mark.parametrize("version", [0, 1])
def test_every_track_has_its_index_corrected(client, volumes, fragmented, version) -> None:
    target = volumes.put(fragmented["two"])
    if version == 0:
        as_version_0(target)
    before = target.read_bytes()
    assert len(tracks(before)) == 2

    [result] = write(client, "atomic", tagged(target, volumes))

    after = target.read_bytes()
    assert result["ok"], result
    assert moofs(after)[0] > moofs(before)[0]
    assert pointed_at(after) == pointed_at(before)


def test_a_file_without_an_index_is_written(client, volumes, fragmented) -> None:
    target = volumes.put(fragmented["no_index"])
    assert not any(kind == b"mfra" for kind, _, _ in boxes(target.read_bytes()))

    [result] = write(client, "atomic", tagged(target, volumes))

    assert result["ok"], result
    assert read(client, target)[0]["tags"]["comment"] == LONG


def _beside_a_fragment(data: bytearray) -> None:
    """The last entry of the index is off by one byte; the earlier ones are right."""
    start = len(data) - len(index(bytes(data)))
    moof = moofs(bytes(data))[-1]
    at = data.rindex(moof.to_bytes(8, "big"), start)
    data[at : at + 8] = (moof + 1).to_bytes(8, "big")


def _too_many_entries(data: bytearray) -> None:
    start = data.index(b"tfra", len(data) - len(index(bytes(data))))
    data[start + 16 : start + 20] = (10_000).to_bytes(4, "big")  # number of entries


@pytest.mark.parametrize("damage", [_beside_a_fragment, _too_many_entries])
def test_a_damaged_index_stays_as_it_is(client, volumes, fragmented, caplog, damage) -> None:
    target = volumes.put(fragmented["one"])
    data = bytearray(target.read_bytes())
    damage(data)
    target.write_bytes(data)

    with caplog.at_level(logging.WARNING):
        [result] = write(client, "atomic", tagged(target, volumes))

    after = target.read_bytes()
    assert result["ok"], result
    assert moofs(after)[0] > moofs(bytes(data))[0]
    assert index(after) == index(bytes(data))
    assert "index of fragments" in caplog.text


def test_fragments_that_cannot_be_followed_fail_the_write(
    client, volumes, fragmented, monkeypatch
) -> None:
    target = volumes.put(fragmented["one"])
    before = target.read_bytes()
    one_too_many = FragmentIndex(moofs=len(moofs(before)) + 1, size=len(index(before)), entries=[])
    monkeypatch.setattr(mp4, "read_index", lambda _path: one_too_many)

    [result] = write(client, "atomic", tagged(target, volumes))

    assert result["error"] == "write_failed"
    assert target.read_bytes() == before
