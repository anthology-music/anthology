"""The certificate of the operator's own authority (spec: client-apps, Certificate of the
operator).

``ANTHOLOGY_TLS_CA_FILE`` is read once, at the start, and the server refuses to start unless the
file holds exactly one certificate of an authority and no private key. What is offered for
download is that certificate written anew, never the file's content.
"""

import logging
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.serialization import pkcs12

from anthology.db.types import utcnow

logger = logging.getLogger(__name__)

LIMIT = 64 * 1024
_PEM = re.compile(r"-----BEGIN ([^-\n]+)-----.*?-----END \1-----", re.DOTALL)
# PEM of every kind (PKCS #8, RSA, EC, encrypted, OpenSSH, PGP, SSH2) and PuTTY's files.
_PRIVATE = re.compile(r"BEGIN[^\n]*PRIVATE KEY|PuTTY-User-Key-File", re.IGNORECASE)


class AuthorityError(Exception):
    pass


@dataclass(frozen=True)
class Authority:
    pem: bytes
    # SHA-256 of the certificate, as browsers and systems show it.
    fingerprint: str
    name: str
    not_after: datetime

    @property
    def expired(self) -> bool:
        return self.not_after < utcnow()


def load(path: Path) -> Authority:
    """The authority of the file; raises ``AuthorityError`` with the reason."""

    def refuse(reason: str) -> AuthorityError:
        return AuthorityError(f"ANTHOLOGY_TLS_CA_FILE ({path}): {reason}")

    try:
        with path.open("rb") as file:
            data = file.read(LIMIT + 1)
    except OSError as error:
        raise refuse(f"cannot be read ({error.strerror})") from error
    if len(data) > LIMIT:
        raise refuse("is too large for one certificate")
    try:
        text = data.decode("utf-8")
        binary = "\0" in text
    except UnicodeDecodeError:
        text, binary = "", True
    if binary:
        if _is_private_key(data):
            raise refuse("contains a private key; configure the certificate only")
        raise refuse("is not a PEM file")
    if _PRIVATE.search(text):
        raise refuse("contains a private key; configure the certificate only")
    blocks = [match for match in _PEM.finditer(text)]
    if not blocks:
        raise refuse("holds no certificate in PEM format")
    if len(blocks) > 1 or text.count("-----BEGIN") > 1:
        raise refuse("holds more than one certificate or block; configure one certificate")
    try:
        certificate = x509.load_pem_x509_certificate(blocks[0][0].encode())
        constraints = certificate.extensions.get_extension_for_class(x509.BasicConstraints)
        authority = constraints.value.ca
    except x509.ExtensionNotFound:
        authority = False
    except ValueError as error:
        raise refuse("holds no readable certificate") from error
    if not authority:
        raise refuse("is not the certificate of an authority (basic constraints CA)")
    fingerprint = certificate.fingerprint(hashes.SHA256()).hex(":").upper()
    loaded = Authority(
        pem=certificate.public_bytes(serialization.Encoding.PEM),
        fingerprint=fingerprint,
        name=certificate.subject.rfc4514_string(),
        not_after=certificate.not_valid_after_utc,
    )
    if loaded.expired:
        logger.warning("the certificate in ANTHOLOGY_TLS_CA_FILE expired on %s", loaded.not_after)
    return loaded


def _is_private_key(data: bytes) -> bool:
    """A key in one of the binary forms (DER, PKCS #12)."""
    for load_key in (
        lambda: serialization.load_der_private_key(data, None),
        lambda: pkcs12.load_key_and_certificates(data, None)[0],
    ):
        try:
            if load_key() is not None:
                return True
        except TypeError:  # it is encrypted
            return True
        except ValueError:
            continue
    return False
