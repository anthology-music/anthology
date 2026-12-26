"""The certificate of the operator's authority (spec: client-apps, Certificate of the operator):
generated certificates and keys."""

import hashlib
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID

from anthology.api.app import create_app
from anthology.client_apps import authority
from anthology.core.config import Settings
from anthology.db.types import utcnow
from tests.client_apps_helpers import FakeRelease, apps_app, client_for
from tests.users_helpers import setup_admin

KEY = ec.generate_private_key(ec.SECP256R1())
ENCODING = serialization.Encoding


def certificate(*, ca: bool | None = True, until: datetime | None = None) -> x509.Certificate:
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Test Authority")])
    until = until or utcnow() + timedelta(days=30)
    builder = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(KEY.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(until - timedelta(days=60))
        .not_valid_after(until)
    )
    if ca is not None:
        builder = builder.add_extension(x509.BasicConstraints(ca=ca, path_length=None), True)
    return builder.sign(KEY, hashes.SHA256())


def pem(cert: x509.Certificate | None = None) -> bytes:
    return (cert or certificate()).public_bytes(ENCODING.PEM)


def private(format_: serialization.PrivateFormat, key=KEY, encoding=ENCODING.PEM, password=None):
    protection = (
        serialization.BestAvailableEncryption(password)
        if password
        else serialization.NoEncryption()
    )
    return key.private_bytes(encoding, format_, protection)


PKCS8 = serialization.PrivateFormat.PKCS8
TRADITIONAL = serialization.PrivateFormat.TraditionalOpenSSL
RSA = rsa.generate_private_key(public_exponent=65537, key_size=2048)
KEYS = {
    "pkcs8": private(PKCS8),
    "encrypted pkcs8": private(PKCS8, password=b"secret"),
    "ec": private(TRADITIONAL),
    "rsa": private(TRADITIONAL, RSA),
    "encrypted rsa": private(TRADITIONAL, RSA, password=b"secret"),
    "openssh": private(serialization.PrivateFormat.OpenSSH),
    "der": private(PKCS8, encoding=ENCODING.DER),
    "encrypted der": private(PKCS8, encoding=ENCODING.DER, password=b"secret"),
    "pkcs12": pkcs12.serialize_key_and_certificates(
        b"ca", KEY, certificate(), None, serialization.NoEncryption()
    ),
    "pgp": b"-----BEGIN PGP PRIVATE KEY BLOCK-----\nabc\n-----END PGP PRIVATE KEY BLOCK-----\n",
    "putty": b"PuTTY-User-Key-File-3: ssh-ed25519\nPrivate-Lines: 1\nabc\n",
}


def write(folder: Path, content: bytes) -> Path:
    path = folder / "ca.pem"
    path.write_bytes(content)
    return path


def refused(path: Path, reason: str) -> None:
    with pytest.raises(authority.AuthorityError, match=reason):
        authority.load(path)


@pytest.mark.parametrize("form", KEYS)
@pytest.mark.parametrize("with_certificate", [False, True])
def test_a_private_key_of_any_form_is_refused(
    tmp_path: Path, form: str, with_certificate: bool
) -> None:
    content = (pem() if with_certificate else b"") + KEYS[form]
    # A binary key behind a certificate is refused as what it is: no PEM file.
    reason = "private key|not a PEM file"

    refused(write(tmp_path, content), reason)


@pytest.mark.scenario("client-apps > Certificate of the operator > File with a private key")
def test_the_server_refuses_to_start_with_a_private_key(settings: Settings, tmp_path: Path) -> None:
    path = write(tmp_path, pem() + KEYS["pkcs8"])

    with pytest.raises(authority.AuthorityError) as error:
        create_app(settings.model_copy(update={"tls_ca_file": path}))

    assert "ANTHOLOGY_TLS_CA_FILE" in str(error.value)
    assert "contains a private key" in str(error.value)


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        (pem() + pem(), "more than one"),
        (
            pem() + b"-----BEGIN DH PARAMETERS-----\nabc\n-----END DH PARAMETERS-----\n",
            "more than one",
        ),
        (pem(certificate(ca=False)), "not the certificate of an authority"),
        (pem(certificate(ca=None)), "not the certificate of an authority"),
        (certificate().public_bytes(ENCODING.DER), "not a PEM file|private key"),
        (b"", "no certificate"),
        (b"hello", "no certificate"),
        (b"-----BEGIN CERTIFICATE-----\nabc\n-----END CERTIFICATE-----\n", "no readable"),
        (b"x" * (authority.LIMIT + 1), "too large"),
    ],
    ids=["two", "chain", "no ca", "no constraints", "der", "empty", "text", "broken", "large"],
)
def test_what_is_not_one_authority_is_refused(tmp_path: Path, content: bytes, reason: str) -> None:
    refused(write(tmp_path, content), reason)


def test_a_missing_file_is_refused(tmp_path: Path) -> None:
    refused(tmp_path / "none.pem", "cannot be read")


def test_an_expired_authority_is_offered_with_a_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    cert = certificate(until=utcnow() - timedelta(days=1))

    loaded = authority.load(write(tmp_path, b"Comment of the operator\n" + pem(cert)))

    assert loaded.expired
    assert "expired" in caplog.text
    assert loaded.pem == pem(cert)  # the certificate written anew, not the file


@pytest.mark.usefixtures("clean_db")
async def test_signed_in_users_download_it_with_its_fingerprint(
    settings: Settings, tmp_path: Path
) -> None:
    cert = certificate()
    path = write(tmp_path, pem(cert))
    async with (
        apps_app(
            settings, tmp_path, FakeRelease("0.2.0"), build_version="edge", tls_ca_file=path
        ) as app,
        client_for(app) as client,
    ):
        admin = await setup_admin(client)

        answer = (await client.get("/api/v1/apps/authority", headers=admin.headers)).json()
        url = urlsplit(answer["url"])
        download = await client.get(f"{url.path}?{url.query}")

    digest = hashlib.sha256(cert.public_bytes(ENCODING.DER)).hexdigest().upper()
    assert answer["fingerprint_sha256"].replace(":", "") == digest
    assert (answer["name"], answer["expired"]) == ("CN=Test Authority", False)
    assert download.content == pem(cert)
    assert download.headers["content-disposition"] == (
        'attachment; filename="anthology-authority.crt"'
    )


@pytest.mark.usefixtures("clean_db")
async def test_without_a_configured_authority(settings: Settings, tmp_path: Path) -> None:
    async with (
        apps_app(settings, tmp_path, FakeRelease("0.2.0"), tls_ca_file=None) as app,
        client_for(app) as client,
    ):
        admin = await setup_admin(client)

        answer = await client.get("/api/v1/apps/authority", headers=admin.headers)

    assert (answer.status_code, answer.json()["detail"]) == (404, "no_authority")


def test_an_empty_setting_is_unset() -> None:
    assert Settings(tls_ca_file="", apps_dir="").tls_ca_file is None
