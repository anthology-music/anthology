"""The signed list of the packages (spec: client-apps, Signed packages): what Tauri's CLI signed
(``fixtures/client_apps``, a throwaway key that was deleted) and, for the other cases, a signer
in Python."""

import base64
import copy
import hashlib
import json
from pathlib import Path

import pytest

from anthology.client_apps import packages
from tests.client_apps_helpers import FIXTURES, FakeRelease, release
from tests.release_signer import Key, signature

VERSION = "0.2.0"


def fixture(file: str) -> bytes:
    return (FIXTURES / file).read_bytes()


def public() -> str:
    return fixture("public.key").decode()


def read(fake: FakeRelease, key: str | None = None, version: str = VERSION):
    return packages.read_list(
        fake.files["packages.json"],
        fake.files["packages.json.sig"],
        key or fake.key.public,
        version,
    )


def refused(fake: FakeRelease, code: str, **kwargs) -> None:
    with pytest.raises(packages.ListError) as error:
        read(fake, **kwargs)
    assert error.value.code == code, error.value


def test_the_server_knows_the_packages_of_a_release() -> None:
    assert packages.PACKAGES == {p.id: p.purposes for p in release.PACKAGES}
    assert packages.LIST_NAME == release.PACKAGE_LIST


def test_what_tauris_cli_signed_is_accepted() -> None:
    listed = packages.read_list(
        fixture("packages.json"), fixture("packages.json.sig"), public(), VERSION
    )

    assert set(listed.packages) == set(packages.PACKAGES)
    for entry in listed.packages.values():
        content = fixture(entry.name)
        assert (entry.size, entry.sha256) == (len(content), hashlib.sha256(content).hexdigest())
        assert (entry.signature is not None) == ("update" in entry.purposes)
        if entry.signature is not None:
            assert packages.verify_signature(content, entry.signature, public()) == [VERSION]


@pytest.mark.parametrize(
    ("content", "key", "version", "code"),
    [
        (lambda data: data + b" ", None, VERSION, packages.CHECK_FAILED),
        (lambda data: data, Key().public, VERSION, packages.CHECK_FAILED),
        (lambda data: data, "", VERSION, packages.CHECK_FAILED),
        (lambda data: data, None, "0.3.0", packages.OTHER_VERSION),
    ],
    ids=["changed list", "another key", "empty key", "another version"],
)
def test_what_tauris_cli_signed_is_refused(content, key, version, code) -> None:
    with pytest.raises(packages.ListError) as error:
        packages.read_list(
            content(fixture("packages.json")),
            fixture("packages.json.sig"),
            public() if key is None else key,
            version,
        )
    assert error.value.code == code


def test_a_changed_trusted_comment_is_refused() -> None:
    lines = base64.b64decode(fixture("packages.json.sig")).decode().splitlines()
    lines[2] = lines[2].replace("version:0.2.0", "version:0.3.0")
    changed = base64.b64encode(("\n".join(lines) + "\n").encode())

    with pytest.raises(packages.ListError) as error:
        packages.read_list(fixture("packages.json"), changed, public(), "0.3.0")

    assert error.value.code == packages.CHECK_FAILED


def test_the_old_algorithm_is_refused() -> None:
    fake = FakeRelease(VERSION)
    lines = base64.b64decode(fake.files["packages.json.sig"]).decode().splitlines()
    signed = base64.b64decode(lines[1])
    lines[1] = base64.b64encode(b"Ed" + signed[2:]).decode()
    fake.files["packages.json.sig"] = base64.b64encode(("\n".join(lines) + "\n").encode())

    refused(fake, packages.CHECK_FAILED)


@pytest.mark.parametrize("broken", [b"", b"nonsense", base64.b64encode(b"a\nb"), b"\xff\xfe"])
def test_what_is_no_signature_is_refused(broken: bytes) -> None:
    fake = FakeRelease(VERSION)
    fake.files["packages.json.sig"] = broken

    refused(fake, packages.CHECK_FAILED)


@pytest.mark.parametrize("comment", ["timestamp:1", "version:0.3.0", "version:0.2.0\tversion:1"])
def test_the_list_must_be_signed_for_the_version(comment: str) -> None:
    fake = FakeRelease(VERSION)
    fake.sign(fake.listed, comment=comment)

    refused(fake, packages.OTHER_VERSION)


def changed(change) -> FakeRelease:
    """A list changed and signed again."""
    fake = FakeRelease(VERSION)
    data = copy.deepcopy(fake.listed)
    change(data)
    fake.sign(data)
    return fake


@pytest.mark.parametrize(
    ("change", "code"),
    [
        (lambda data: data.update(format=2), packages.UNKNOWN_FORMAT),
        (lambda data: data.update(format="1"), packages.UNKNOWN_FORMAT),
        (lambda data: data.pop("format"), packages.UNKNOWN_FORMAT),
        (lambda data: data.update(version="0.3.0"), packages.OTHER_VERSION),
        (lambda data: data.update(packages={}), packages.CHECK_FAILED),
        (lambda data: data["packages"].append(data["packages"][0]), packages.CHECK_FAILED),
        (lambda data: data["packages"][2].pop("signature"), packages.CHECK_FAILED),
        (lambda data: data["packages"][0].pop("sha256"), packages.CHECK_FAILED),
        (lambda data: data["packages"][0].update(size=0), packages.CHECK_FAILED),
        (lambda data: data["packages"][0].update(size=True), packages.CHECK_FAILED),
        (
            lambda data: data["packages"][0].update(size=packages.PACKAGE_LIMIT + 1),
            packages.CHECK_FAILED,
        ),
    ],
)
def test_a_signed_list_of_another_shape_is_refused(change, code: str) -> None:
    refused(changed(change), code)


@pytest.mark.parametrize(
    "file",
    [
        "../evil.deb",
        "/etc/passwd",
        "a/b.deb",
        "a\\b.deb",
        ".hidden",
        "..",
        "",
        "a b.deb",
        "a\n.deb",
        "packages.json",
        "PACKAGES.JSON.SIG",
        "a" * 201,
        7,
    ],
)
def test_unsafe_file_names_are_refused(file) -> None:
    refused(changed(lambda data: data["packages"][0].update(name=file)), packages.CHECK_FAILED)


def test_a_list_beyond_the_limit_is_refused() -> None:
    fake = changed(lambda data: data.update(padding="x" * packages.LIST_LIMIT))

    refused(fake, packages.CHECK_FAILED)


def test_a_package_the_server_does_not_know_is_left_out() -> None:
    fake = changed(
        lambda data: data["packages"].append(
            {
                "id": "android",
                "purposes": ["install"],
                "name": "anthology.apk",
                "size": 1,
                "sha256": "0" * 64,
            }
        )
    )

    assert set(read(fake).packages) == set(packages.PACKAGES)


@pytest.mark.parametrize("value", ["", "  ", "x", base64.b64encode(b"a\nbm90IGEga2V5").decode()])
def test_what_is_no_public_key(value: str) -> None:
    with pytest.raises(ValueError):
        packages.public_key(value)


def test_the_signature_of_the_signer_in_python(tmp_path: Path) -> None:
    key = Key()
    signed = signature(key.private, b"content", "version:1.0.0")

    assert packages.verify_signature(b"content", signed, key.public) == ["1.0.0"]
    with pytest.raises(packages.ListError):
        packages.verify_signature(b"changed", signed, key.public)
    assert json.loads(fixture("packages.json"))["format"] == packages.FORMAT
