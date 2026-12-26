"""Sign the packages of the desktop app and check the result (change app-delivery, ADR 0026).

    python3 tools/release/sign.py <version> <folder> [--public-key <base64>] [--tauri <command>]
                                  [--only <package id>]...

``folder`` holds the packages under their release names (``release.py collect``). Writes the
signature of every update file (``<name>.sig``), the list ``packages.json`` and its signature
``packages.json.sig``, all signed for ``version`` by ``tauri signer sign --app-version``, then
checks every signature, version, size and checksum against the public key (by default the one of
the repository) and exits with 1 on any difference. ``--only`` limits the packages, for the
proof of the workflow ``desktop``, which has those of one system.

The private key comes only from the environment variables ``TAURI_SIGNING_PRIVATE_KEY`` and
``TAURI_SIGNING_PRIVATE_KEY_PASSWORD``; it is never an argument and never printed.

Verifying: minisign's format is read here and Ed25519 is verified by ``ed25519.py`` next to
this file (BLAKE2b comes with ``hashlib``). The job that holds the key therefore installs
nothing but the pinned Tauri CLI, and no cryptography package on the proof's three systems.
"""

import argparse
import base64
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ed25519
import release

KEY = "TAURI_SIGNING_PRIVATE_KEY"
PASSWORD = "TAURI_SIGNING_PRIVATE_KEY_PASSWORD"  # noqa: S105 (the name, not the secret)
# The CLI of the repository, started through Node so that the same command works on Windows.
TAURI = ["node", str(release.ROOT / "client/node_modules/@tauri-apps/cli/tauri.js")]
TRUSTED = "trusted comment: "


class SigningError(Exception):
    pass


def check_signature(file: Path, signature: str, public_key: str, version: str) -> None:
    """``signature`` (the content of a ``.sig``) covers ``file`` for ``version``, made with
    ``public_key``; raises ``SigningError`` otherwise."""
    key_id, key = release.public_key(public_key)
    try:
        lines = base64.b64decode(signature.strip(), validate=True).decode().splitlines()
        signed = base64.b64decode(lines[1], validate=True)
        comment = lines[2].removeprefix(TRUSTED)
        over_comment = base64.b64decode(lines[3], validate=True)
        if len(signed) != 74 or not lines[2].startswith(TRUSTED):
            raise ValueError("unexpected lines")
    except (ValueError, IndexError) as error:
        raise SigningError(f"{file.name}: not a minisign signature ({error})") from error
    # "ED" signs the BLAKE2b-512 of the file; the older "Ed" (the file itself) is refused.
    if signed[:2] != b"ED":
        raise SigningError(f"{file.name}: not a prehashed signature")
    if signed[2:10] != key_id:
        raise SigningError(f"{file.name}: signed with another key than the public key")
    with file.open("rb") as content:
        digest = hashlib.file_digest(content, hashlib.blake2b).digest()
    if not ed25519.verify(key, digest, signed[10:]):
        raise SigningError(f"{file.name}: the signature does not match the file")
    if not ed25519.verify(key, signed[10:] + comment.encode(), over_comment):
        raise SigningError(f"{file.name}: the trusted comment was changed")
    found = [field[8:] for field in comment.split("\t") if field.startswith("version:")]
    if found != [version]:
        said = ", ".join(found) or "no version"
        raise SigningError(f"{file.name}: the signature is for {said}, not for {version}")


def selected(only: list[str] | None) -> list[release.Package]:
    unknown = set(only or []) - {package.id for package in release.PACKAGES}
    if unknown:
        raise SigningError(f"unknown package: {', '.join(sorted(unknown))}")
    return [package for package in release.PACKAGES if not only or package.id in only]


def signature_of(file: Path) -> Path:
    return file.with_name(f"{file.name}.sig")


def read_signature(file: Path) -> str:
    try:
        return signature_of(file).read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        raise SigningError(f"{file.name}: no signature") from None


def verify(version: str, folder: Path, public_key: str, only: list[str] | None = None) -> None:
    """Everything below ``folder`` against the public key; raises ``SigningError``."""
    listed = folder / release.PACKAGE_LIST
    if not listed.is_file():
        raise SigningError(f"no {release.PACKAGE_LIST}")
    check_signature(listed, read_signature(listed), public_key, version)
    packages = selected(only)
    data = json.loads(listed.read_bytes())
    signatures = {}
    for package in packages:
        file = folder / package.file_name(version)
        if not file.is_file():
            raise SigningError(f"missing package: {file.name}")
        if "update" in package.purposes:
            signature = read_signature(file)
            check_signature(file, signature, public_key, version)
            signatures[package.id] = signature
    # Names, purposes, sizes, checksums, signatures and the version, all at once.
    if data != release.package_list(version, folder, signatures, packages):
        raise SigningError(f"{release.PACKAGE_LIST} does not match the packages")


def tauri_sign(file: Path, version: str, command: list[str]) -> None:
    environment = {**os.environ, PASSWORD: os.environ.get(PASSWORD, "")}
    environment.pop("TAURI_SIGNING_PRIVATE_KEY_PATH", None)
    signature_of(file).unlink(missing_ok=True)
    result = subprocess.run(  # noqa: S603
        [*command, "signer", "sign", "--app-version", version, str(file)],
        env=environment,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=600,
    )
    if result.returncode != 0 or not signature_of(file).is_file():
        output = (result.stderr or result.stdout).strip()
        for secret in (environment[KEY], environment[PASSWORD]):
            if secret:
                output = output.replace(secret, "***")
        raise SigningError(f"signing {file.name} failed ({result.returncode}): {output}")


def sign(
    version: str,
    folder: Path,
    public_key: str,
    command: list[str] = TAURI,
    only: list[str] | None = None,
) -> None:
    try:
        release.public_key(public_key)
    except ValueError as error:
        raise SigningError(f"public key: {error}") from error
    if not os.environ.get(KEY):
        raise SigningError(f"no private key: {KEY} is not set")
    packages = selected(only)
    missing = [name for p in packages if not (folder / (name := p.file_name(version))).is_file()]
    if missing:
        raise SigningError(f"missing package: {', '.join(missing)}")
    signatures = {}
    for package in packages:
        if "update" in package.purposes:
            file = folder / package.file_name(version)
            tauri_sign(file, version, command)
            signatures[package.id] = read_signature(file)
    listed = folder / release.PACKAGE_LIST
    data = release.package_list(version, folder, signatures, packages)
    listed.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
    tauri_sign(listed, version, command)
    verify(version, folder, public_key, only)


def command_of(value: str) -> list[str]:
    """``--tauri``: a program, or a command line."""
    parts = [value] if Path(value).is_file() else shlex.split(value, posix=os.name != "nt")
    return [shutil.which(parts[0]) or parts[0], *parts[1:]]


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("version")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--public-key")
    parser.add_argument("--tauri")
    parser.add_argument("--only", action="append", metavar="ID")
    arguments = parser.parse_args(argv)
    version = arguments.version.removeprefix("v")
    try:
        sign(
            version,
            arguments.folder,
            release.release_key() if arguments.public_key is None else arguments.public_key,
            TAURI if arguments.tauri is None else command_of(arguments.tauri),
            arguments.only,
        )
    except (SigningError, OSError, subprocess.TimeoutExpired) as error:
        print(error, file=sys.stderr)
        return 1
    print(f"signed and checked: {arguments.folder / release.PACKAGE_LIST}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
