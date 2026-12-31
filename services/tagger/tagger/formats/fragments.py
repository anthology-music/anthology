"""The index of the fragments of a fragmented MP4 (ISO/IEC 14496-12: `mfra`, `tfra`).

The index, at the end of the file, holds the position of each indexed `moof` box. mutagen moves
the fragments when the tags in front of them grow or shrink, but leaves those positions, and a
player that seeks by the index (ExoPlayer) then reads beside its fragment. The positions have
fixed widths, so they are corrected in place and no box changes its size.
"""

import logging
import os
import struct
from dataclasses import dataclass
from typing import BinaryIO

logger = logging.getLogger(__name__)

# Version, flags, track ID, the lengths of the three trailing fields, number of entries.
_TFRA_HEADER = 16


@dataclass(frozen=True)
class _Entry:
    position: int  # of the `moof` position, from the start of `mfra`
    width: int
    moof: int  # which top-level `moof` of the file it points to, counted from 0


@dataclass(frozen=True)
class FragmentIndex:
    moofs: int
    size: int  # of `mfra`
    entries: list[_Entry]

    def follow(self, path: str) -> None:
        """Point every entry at its fragment again, after the boxes of ``path`` have moved.

        Raises ``ValueError``, and changes nothing, if that is not possible: the caller's write
        must fail then.
        """
        with open(path, "r+b") as file:
            moofs, mfra = _top_level(file)
            if len(moofs) != self.moofs or mfra is None or mfra[1] != self.size:
                raise ValueError("the fragments or their index changed while writing the tags")
            patches = []
            for entry in self.entries:
                value = moofs[entry.moof]
                if value >= 1 << (8 * entry.width):
                    raise ValueError("a fragment moved beyond what the index can hold")
                patches.append((mfra[0] + entry.position, value.to_bytes(entry.width, "big")))
            for position, value in patches:
                file.seek(position)
                file.write(value)


def read_index(path: str) -> FragmentIndex | None:
    """The index of ``path``; None if there is none, or one that is wrong already.

    Reads the headers of the top-level boxes and the index itself, not the media.
    """
    with open(path, "rb") as file:
        moofs, mfra = _top_level(file)
        if mfra is None:
            return None
        file.seek(mfra[0])
        box = file.read(mfra[1])
    ordinals = {position: ordinal for ordinal, position in enumerate(moofs)}
    try:
        entries = _entries(box, ordinals)
    except ValueError as error:
        logger.warning("index of fragments of %s left as it is: %s", path, error)
        return None
    return FragmentIndex(moofs=len(moofs), size=mfra[1], entries=entries)


def _box(header: bytes, available: int) -> tuple[bytes, int, int] | None:
    """Type, size and header size of the box that ``header`` starts, or None if it is not one
    that fits into the ``available`` bytes."""
    if len(header) < 8:
        return None
    size, kind = struct.unpack(">I4s", header[:8])
    start = 8
    if size == 1:
        if len(header) < 16:
            return None
        size = struct.unpack(">Q", header[8:16])[0]
        start = 16
    elif size == 0:  # to the end
        size = available
    if not start <= size <= available:
        return None
    return kind, size, start


def _top_level(file: BinaryIO) -> tuple[list[int], tuple[int, int] | None]:
    """The positions of the top-level `moof` boxes, and position and size of `mfra`."""
    length = os.fstat(file.fileno()).st_size
    position = 0
    moofs: list[int] = []
    mfra = None
    while position < length:
        file.seek(position)
        box = _box(file.read(16), length - position)
        if box is None:
            break
        kind, size, _ = box
        if kind == b"moof":
            moofs.append(position)
        elif kind == b"mfra":
            mfra = (position, size)
        position += size
    return moofs, mfra


def _children(box: bytes, start: int):
    """Type, position of the content and end of every box inside ``box`` from ``start`` on."""
    position = start
    while position < len(box):
        child = _box(box[position : position + 16], len(box) - position)
        if child is None:
            raise ValueError("a box of the index does not fit into it")
        kind, size, header = child
        yield kind, position + header, position + size
        position += size


def _entries(mfra: bytes, ordinals: dict[int, int]) -> list[_Entry]:
    header = _box(mfra[:16], len(mfra))
    if header is None:
        raise ValueError("the index is cut off")
    entries: list[_Entry] = []
    for kind, start, end in _children(mfra, header[2]):
        if kind != b"tfra":
            continue
        if end - start < _TFRA_HEADER:
            raise ValueError("a track's index is too short")
        version = mfra[start]
        if version > 1:
            raise ValueError(f"unknown version {version} of a track's index")
        lengths, count = struct.unpack(">II", mfra[start + 8 : start + _TFRA_HEADER])
        width = 8 if version else 4
        # time, moof position, then the numbers of traf, trun and sample.
        record = 2 * width + sum(((lengths >> shift) & 3) + 1 for shift in (4, 2, 0))
        if start + _TFRA_HEADER + count * record > end:
            raise ValueError("a track's index is shorter than its number of entries")
        for number in range(count):
            position = start + _TFRA_HEADER + number * record + width
            moof = ordinals.get(int.from_bytes(mfra[position : position + width], "big"))
            if moof is None:
                raise ValueError("an entry does not point to the start of a fragment")
            entries.append(_Entry(position=position, width=width, moof=moof))
    return entries
