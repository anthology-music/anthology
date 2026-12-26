"""A signer in Python that writes what ``tauri signer sign`` writes, for the tests of the release
tool: throwaway keys only. Run as a script it stands in for the CLI:
``release_signer.py signer sign --app-version <version> <file>``.
"""

import base64
import hashlib
import os
import sys
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

PASSWORD = "throwaway"


class Key:
    def __init__(self) -> None:
        self.id = os.urandom(8)
        self.seed = os.urandom(32)

    @property
    def private(self) -> str:
        return base64.b64encode(self.id + self.seed).decode()

    @property
    def public(self) -> str:
        raw = Ed25519PrivateKey.from_private_bytes(self.seed).public_key().public_bytes_raw()
        line = base64.b64encode(b"Ed" + self.id + raw).decode()
        return base64.b64encode(f"untrusted comment: test\n{line}\n".encode()).decode()


def signature(private: str, content: bytes, comment: str) -> str:
    """The content of a ``.sig``: minisign's prehashed signature, in Base64."""
    data = base64.b64decode(private)
    key_id, key = data[:8], Ed25519PrivateKey.from_private_bytes(data[8:])
    signed = key.sign(hashlib.blake2b(content).digest())
    lines = [
        "untrusted comment: signature from a test key",
        base64.b64encode(b"ED" + key_id + signed).decode(),
        f"trusted comment: {comment}",
        base64.b64encode(key.sign(signed + comment.encode())).decode(),
    ]
    return base64.b64encode(("\n".join(lines) + "\n").encode()).decode()


def main(argv: list[str]) -> None:
    command, action, option, version, file = argv
    if (command, action, option) != ("signer", "sign", "--app-version"):
        sys.exit(f"unexpected arguments: {argv}")
    private = os.environ["TAURI_SIGNING_PRIVATE_KEY"]
    if os.environ["TAURI_SIGNING_PRIVATE_KEY_PASSWORD"] != PASSWORD:
        # As talkative as a tool should not be, so that the redaction is tested.
        sys.exit(f"Wrong password for {private}")
    path = Path(file)
    comment = f"timestamp:1\tfile:{path.name}\tversion:{version}"
    Path(f"{file}.sig").write_text(signature(private, path.read_bytes(), comment))


if __name__ == "__main__":
    main(sys.argv[1:])
