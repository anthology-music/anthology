"""Signing the packages of the desktop app (change app-delivery): ``tools/release/sign.py``
signs and checks, with a signer in Python in place of Tauri's CLI, and reads what the real CLI
signed (``fixtures/release_signing``, made with a throwaway key that was deleted)."""

import base64
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from release_signer import PASSWORD, Key, signature

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).parent / "fixtures/release_signing"
SIGNER = [sys.executable, str(Path(__file__).parent / "release_signer.py")]
VERSION = "0.2.0"

spec = importlib.util.spec_from_file_location("sign_tool", ROOT / "tools/release/sign.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)
release, ed25519 = tool.release, tool.ed25519


@pytest.fixture
def key(monkeypatch: pytest.MonkeyPatch) -> Key:
    key = Key()
    monkeypatch.setenv("TAURI_SIGNING_PRIVATE_KEY", key.private)
    monkeypatch.setenv("TAURI_SIGNING_PRIVATE_KEY_PASSWORD", PASSWORD)
    return key


def packages(folder: Path, only: list[str] | None = None) -> Path:
    folder.mkdir(exist_ok=True)
    for package in tool.selected(only):
        (folder / package.file_name(VERSION)).write_text(package.id)
    return folder


def name(package_id: str) -> str:
    return tool.selected([package_id])[0].file_name(VERSION)


@pytest.fixture
def signed(tmp_path: Path, key: Key) -> Path:
    folder = packages(tmp_path / "packages")
    tool.sign(VERSION, folder, key.public, SIGNER)
    return folder


def resign(folder: Path, file: Path, key: Key, comment: str) -> None:
    (folder / f"{file.name}.sig").write_text(signature(key.private, file.read_bytes(), comment))


def test_the_list_names_every_package_and_the_signatures_of_updates(signed: Path, key: Key) -> None:
    data = json.loads((signed / "packages.json").read_bytes())

    assert (data["format"], data["version"]) == (1, VERSION)
    assert {entry["id"]: entry["purposes"] for entry in data["packages"]} == {
        "linux-deb": ["install"],
        "linux-rpm": ["install"],
        "windows-nsis": ["install", "update"],
        "macos-dmg": ["install"],
        "macos-update": ["update"],
        "android-apk": ["install", "update"],
    }
    for entry in data["packages"]:
        assert entry["size"] == len(entry["id"])
        sig = signed / f"{entry['name']}.sig"
        assert ("signature" in entry) == sig.exists() == ("update" in entry["purposes"])
        if "signature" in entry:
            assert entry["signature"] == sig.read_text()
    assert name("macos-update") == "anthology-desktop-0.2.0-macos-universal.app.tar.gz"
    tool.verify(VERSION, signed, key.public)


@pytest.mark.parametrize(
    "package",
    ["linux-deb", "linux-rpm", "windows-nsis", "macos-dmg", "macos-update", "android-apk"],
)
def test_a_changed_file_is_noticed(signed: Path, key: Key, package: str) -> None:
    (signed / name(package)).write_text("other")

    with pytest.raises(tool.SigningError, match=r"does not match"):
        tool.verify(VERSION, signed, key.public)


def test_a_changed_list_is_noticed(signed: Path, key: Key) -> None:
    listed = signed / "packages.json"
    listed.write_text(listed.read_text().replace('"format": 1', '"format": 2'))

    with pytest.raises(tool.SigningError, match=r"packages\.json: the signature does not match"):
        tool.verify(VERSION, signed, key.public)


@pytest.mark.parametrize("field", ["size", "sha256", "name", "purposes", "signature", "version"])
def test_a_signed_list_that_differs_from_the_packages_is_refused(
    signed: Path, key: Key, field: str
) -> None:
    listed = signed / "packages.json"
    data = json.loads(listed.read_bytes())
    if field == "version":
        data["version"] = "0.1.0"
    else:
        data["packages"][2][field] = 7
    listed.write_text(json.dumps(data))
    resign(signed, listed, key, f"timestamp:1\tfile:packages.json\tversion:{VERSION}")

    with pytest.raises(tool.SigningError, match=r"does not match the packages"):
        tool.verify(VERSION, signed, key.public)


def test_another_key_is_refused(tmp_path: Path, key: Key) -> None:
    folder = packages(tmp_path / "packages")

    with pytest.raises(tool.SigningError, match=r"signed with another key"):
        tool.sign(VERSION, folder, Key().public, SIGNER)


def test_a_forged_key_id_does_not_help(signed: Path, key: Key) -> None:
    other = Key()
    other.id = key.id

    with pytest.raises(tool.SigningError, match=r"does not match the file"):
        tool.verify(VERSION, signed, other.public)


@pytest.mark.parametrize(
    ("comment", "said"),
    [
        ("timestamp:1\tfile:x\tversion:0.1.0", "0.1.0"),
        ("timestamp:1\tfile:x", "no version"),
        ("timestamp:1\tfile:x\tversion:0.2.0\tversion:0.1.0", "0.2.0, 0.1.0"),
    ],
)
def test_the_version_in_the_signature_counts(signed: Path, key: Key, comment, said) -> None:
    resign(signed, signed / name("windows-nsis"), key, comment)

    with pytest.raises(tool.SigningError, match=rf"the signature is for {said}, not for 0\.2\.0"):
        tool.verify(VERSION, signed, key.public)


def test_a_changed_trusted_comment_is_noticed(signed: Path, key: Key) -> None:
    sig = signed / f"{name('windows-nsis')}.sig"
    text = base64.b64decode(sig.read_text()).decode().replace("timestamp:1", "timestamp:2")
    sig.write_text(base64.b64encode(text.encode()).decode())

    with pytest.raises(tool.SigningError, match=r"trusted comment was changed"):
        tool.verify(VERSION, signed, key.public)


@pytest.mark.parametrize("content", ["", "not base64 !", base64.b64encode(b"one line").decode()])
def test_a_broken_signature_is_refused(signed: Path, key: Key, content: str) -> None:
    (signed / "packages.json.sig").write_text(content)

    with pytest.raises(tool.SigningError, match=r"not a minisign signature"):
        tool.verify(VERSION, signed, key.public)


@pytest.mark.parametrize("missing", ["packages.json.sig", "packages.json", "nsis.sig", "dmg"])
def test_a_missing_file_is_noticed(signed: Path, key: Key, missing: str) -> None:
    path = {"nsis.sig": f"{name('windows-nsis')}.sig", "dmg": name("macos-dmg")}
    (signed / path.get(missing, missing)).unlink()

    with pytest.raises(tool.SigningError, match=r"no |missing"):
        tool.verify(VERSION, signed, key.public)


def test_every_package_is_required(tmp_path: Path, key: Key) -> None:
    folder = packages(tmp_path / "packages")
    (folder / name("macos-update")).unlink()

    with pytest.raises(tool.SigningError, match=r"missing package: .*app\.tar\.gz"):
        tool.sign(VERSION, folder, key.public, SIGNER)
    assert not (folder / "packages.json").exists()


def test_only_the_named_packages(tmp_path: Path, key: Key) -> None:
    folder = packages(tmp_path / "packages", ["windows-nsis"])

    tool.sign(VERSION, folder, key.public, SIGNER, ["windows-nsis"])

    data = json.loads((folder / "packages.json").read_bytes())
    assert [entry["id"] for entry in data["packages"]] == ["windows-nsis"]
    with pytest.raises(tool.SigningError, match=r"missing package"):
        tool.verify(VERSION, folder, key.public)
    with pytest.raises(tool.SigningError, match=r"unknown package: ios"):
        tool.sign(VERSION, folder, key.public, SIGNER, ["ios"])


@pytest.mark.parametrize("value", ["", None])
def test_no_private_key_stops(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: str | None
) -> None:
    if value is None:
        monkeypatch.delenv("TAURI_SIGNING_PRIVATE_KEY", raising=False)
    else:
        monkeypatch.setenv("TAURI_SIGNING_PRIVATE_KEY", value)

    with pytest.raises(tool.SigningError, match=r"no private key"):
        tool.sign(VERSION, packages(tmp_path / "packages"), Key().public, SIGNER)


def test_no_public_key_stops(tmp_path: Path, key: Key) -> None:
    with pytest.raises(tool.SigningError, match=r"public key: empty"):
        tool.sign(VERSION, packages(tmp_path / "packages"), "", SIGNER)


def test_a_failing_signer_stops_without_printing_the_key(
    tmp_path: Path,
    key: Key,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("TAURI_SIGNING_PRIVATE_KEY_PASSWORD", "wrong")
    folder = packages(tmp_path / "packages")

    status = tool.main(
        ["v0.2.0", str(folder), "--public-key", key.public, "--tauri", " ".join(SIGNER)]
    )

    output = capsys.readouterr()
    assert status == 1
    assert "failed (1): Wrong password for ***" in output.err
    assert key.private not in output.out + output.err


def test_the_command_takes_the_tag_and_the_key_of_the_repository(
    tmp_path: Path, key: Key, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = packages(tmp_path / "packages")
    monkeypatch.setattr(release, "release_key", lambda: key.public)

    assert tool.main(["v0.2.0", str(folder), "--tauri", " ".join(SIGNER)]) == 0
    tool.verify(VERSION, folder, key.public)


def test_it_runs_as_a_script(tmp_path: Path, key: Key) -> None:
    folder = packages(tmp_path / "packages")

    arguments = ["--public-key", key.public, "--tauri", " ".join(SIGNER)]

    result = subprocess.run(  # noqa: S603
        [sys.executable, str(ROOT / "tools/release/sign.py"), VERSION, str(folder), *arguments],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert key.private not in result.stdout + result.stderr


def test_what_tauris_cli_signed_is_accepted(tmp_path: Path) -> None:
    public = (FIXTURES / "public.key").read_text().strip()
    sig = (FIXTURES / "signed.txt.sig").read_text()

    tool.check_signature(FIXTURES / "signed.txt", sig, public, VERSION)

    changed = shutil.copyfile(FIXTURES / "signed.txt", tmp_path / "signed.txt")
    changed.write_text(changed.read_text() + " ")
    with pytest.raises(tool.SigningError, match=r"does not match the file"):
        tool.check_signature(changed, sig, public, VERSION)


def test_ed25519_agrees_with_cryptography() -> None:
    for length in range(0, 40, 3):
        private = Ed25519PrivateKey.generate()
        public = private.public_key().public_bytes_raw()
        message = bytes(range(length))
        signed = private.sign(message)

        assert ed25519.verify(public, message, signed)
        assert not ed25519.verify(public, message + b"x", signed)
        for index in (0, 31, 32, 63):
            broken = signed[:index] + bytes([signed[index] ^ 1]) + signed[index + 1 :]
            assert not ed25519.verify(public, message, broken)
        # The same signature with the group order added to its scalar (malleability).
        scalar = int.from_bytes(signed[32:], "little") + ed25519.ORDER
        assert not ed25519.verify(public, message, signed[:32] + scalar.to_bytes(32, "little"))
    assert not ed25519.verify(b"\xff" * 32, b"", bytes(64))
    assert release.PACKAGE_LIST == "packages.json"
