"""The signed list of the packages and the files it covers (spec: client-apps, Signed packages).

The list ``packages.json`` and its signature are written by ``tools/release/sign.py``; a server
accepts a file only if the list is signed with the project's key for the server's own version and
the file's size and checksum match. Signatures are minisign's, as Tauri's CLI writes them: Base64
around the text, only the prehashed ``ED`` (Ed25519 over the BLAKE2b-512 of the content), and a
global signature over signature and trusted comment.

Reading, hashing and verifying block; the callers run them in a thread.
"""

import base64
import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

# What a release of this version holds, and what each package is for
# (the same as ``PACKAGES`` of ``tools/release/release.py``; a test compares them).
PACKAGES: dict[str, tuple[str, ...]] = {
    "linux-deb": ("install",),
    "linux-rpm": ("install",),
    "windows-nsis": ("install", "update"),
    "macos-dmg": ("install",),
    "macos-update": ("update",),
    "android-apk": ("install", "update"),
}
# What a package is served as, if not as any file: without its own type some browsers save the
# Android app under a name that nobody can open.
MEDIA_TYPES = {"android-apk": "application/vnd.android.package-archive"}
LIST_NAME = "packages.json"
SIGNATURE_NAME = f"{LIST_NAME}.sig"
FORMAT = 1
# Fixed limits: what is larger is not read.
LIST_LIMIT = 64 * 1024
SIGNATURE_LIMIT = 8 * 1024
PACKAGE_LIMIT = 512 * 1024 * 1024
MAX_ENTRIES = 32

CHECK_FAILED = "check_failed"
OTHER_VERSION = "other_version"
UNKNOWN_FORMAT = "unknown_format"
UNREADABLE = "unreadable"

_TRUSTED = "trusted comment: "
# A plain name: no folders, nothing hidden, no spaces.
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,199}")
_SHA256 = re.compile(r"[0-9a-f]{64}")


class ListError(Exception):
    """Why a list is not accepted; ``code`` is shown to users."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Entry:
    id: str
    purposes: tuple[str, ...]
    name: str
    size: int
    sha256: str
    # The minisign signature of an update file, as the app's updater expects it.
    signature: str | None


@dataclass(frozen=True)
class PackageList:
    version: str
    # The packages this server knows, by ID.
    packages: dict[str, Entry]


def media_type(package: str) -> str:
    return MEDIA_TYPES.get(package, "application/octet-stream")


def public_key(value: str) -> tuple[bytes, Ed25519PublicKey]:
    """Key ID and key of a public key as ``tauri signer generate`` writes it; raises
    ``ValueError``."""
    if not value.strip():
        raise ValueError("no public key")
    lines = base64.b64decode(value.strip(), validate=True).decode().splitlines()
    if len(lines) < 2:
        raise ValueError("not a minisign public key")
    data = base64.b64decode(lines[1].strip(), validate=True)
    if len(data) != 42 or data[:2] != b"Ed":
        raise ValueError("not a minisign public key")
    return data[2:10], Ed25519PublicKey.from_public_bytes(data[10:])


def verify_signature(content: bytes, signature: str, key: str) -> list[str]:
    """``signature`` (the content of a ``.sig``) covers ``content`` and was made with ``key``;
    returns the versions the trusted comment names and raises ``ListError`` otherwise."""
    try:
        key_id, verifier = public_key(key)
        lines = base64.b64decode(signature.strip(), validate=True).decode().splitlines()
        signed = base64.b64decode(lines[1], validate=True)
        if not lines[2].startswith(_TRUSTED):
            raise ValueError("unexpected lines")
        comment = lines[2].removeprefix(_TRUSTED)
        over_comment = base64.b64decode(lines[3], validate=True)
    except (ValueError, IndexError) as error:
        raise ListError(CHECK_FAILED, f"not a minisign signature ({error})") from error
    # "ED" signs the BLAKE2b-512 of the file; the older "Ed" (the file itself) is refused.
    if len(signed) != 74 or signed[:2] != b"ED":
        raise ListError(CHECK_FAILED, "not a prehashed signature")
    if signed[2:10] != key_id:
        raise ListError(CHECK_FAILED, "signed with another key")
    try:
        verifier.verify(signed[10:], hashlib.blake2b(content).digest())
        # Before the comment is read: it is covered by the global signature only.
        verifier.verify(over_comment, signed[10:] + comment.encode())
    except InvalidSignature:
        raise ListError(CHECK_FAILED, "the signature does not match") from None
    return [field[8:] for field in comment.split("\t") if field.startswith("version:")]


def read_list(content: bytes, signature: bytes, key: str, version: str) -> PackageList:
    """The list, if the key signed it for ``version``; raises ``ListError``."""
    if len(content) > LIST_LIMIT or len(signature) > SIGNATURE_LIMIT:
        raise ListError(CHECK_FAILED, "the list or its signature is too large")
    signed_for = verify_signature(content, signature.decode("ascii", errors="replace"), key)
    if signed_for != [version]:
        raise ListError(OTHER_VERSION, f"signed for {signed_for}, not for {version}")
    try:
        data = json.loads(content)
        listed_format, listed_version, entries = data["format"], data["version"], data["packages"]
    except (ValueError, KeyError, TypeError, RecursionError) as error:
        raise ListError(UNKNOWN_FORMAT, "not a list of packages") from error
    if type(listed_format) is not int or listed_format != FORMAT:
        raise ListError(UNKNOWN_FORMAT, f"unknown format {listed_format!r}")
    if listed_version != version:
        raise ListError(OTHER_VERSION, f"the list is of {listed_version!r}, not of {version}")
    if not isinstance(entries, list) or len(entries) > MAX_ENTRIES:
        raise ListError(CHECK_FAILED, "the list has no packages or too many")
    parsed = [_entry(entry) for entry in entries]
    if len({entry.id for entry in parsed}) != len(parsed) or len(
        {entry.name.casefold() for entry in parsed}
    ) != len(parsed):
        raise ListError(CHECK_FAILED, "a package or a file is listed twice")
    return PackageList(version, {entry.id: entry for entry in parsed if entry.id in PACKAGES})


def _entry(data: object) -> Entry:
    try:
        package_id, name, size = data["id"], data["name"], data["size"]
        checksum, purposes = data["sha256"], data["purposes"]
        signature = data.get("signature")
    except (KeyError, TypeError, AttributeError) as error:
        raise ListError(CHECK_FAILED, "an entry is incomplete") from error
    if not isinstance(package_id, str) or not isinstance(purposes, list):
        raise ListError(CHECK_FAILED, "an entry is malformed")
    if (
        not isinstance(name, str)
        or not _NAME.fullmatch(name)
        or name.casefold() in (LIST_NAME, SIGNATURE_NAME)
    ):
        raise ListError(CHECK_FAILED, f"unsafe file name {name!r}")
    if type(size) is not int or not 0 < size <= PACKAGE_LIMIT:
        raise ListError(CHECK_FAILED, f"{name}: size {size!r} is beyond the limits")
    if not isinstance(checksum, str) or not _SHA256.fullmatch(checksum):
        raise ListError(CHECK_FAILED, f"{name}: no checksum")
    if "update" in purposes and not (
        isinstance(signature, str) and 0 < len(signature) <= SIGNATURE_LIMIT
    ):
        raise ListError(CHECK_FAILED, f"{name}: an update file without signature")
    return Entry(
        id=package_id,
        purposes=tuple(str(purpose) for purpose in purposes),
        name=name,
        size=size,
        sha256=checksum,
        signature=signature if "update" in purposes else None,
    )


def read_limited(path: Path, limit: int) -> bytes:
    """At most ``limit`` + 1 bytes of a regular file (a longer one fails the check)."""
    if not path.is_file():
        raise FileNotFoundError(path)
    with path.open("rb") as file:
        return file.read(limit + 1)


def file_digest(path: Path) -> str:
    with path.open("rb") as content:
        return hashlib.file_digest(content, "sha256").hexdigest()
