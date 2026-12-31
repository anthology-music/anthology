"""The server of the emulator proof as a release, for the cases of an update (change
android-app): its packages lie in the operator's folder, signed with a key made on the spot.

    python proof_release.py publish <apps folder> <version> <apk> <key file>
        writes the folder and prints the public key (run in server/)
    uvicorn proof_release:create_app --factory --app-dir tools/android-check
        the server, which trusts ANTHOLOGY_PROOF_PUBLIC_KEY instead of the project's key

Tests only: the key that a real server trusts is a constant that no setting changes.
"""

import base64
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path


def publish(folder: Path, version: str, apk: Path, key_file: Path) -> str:
    # The signer of the release tool's tests.
    sys.path.insert(0, os.getcwd())
    from tests.release_signer import Key, signature

    key = Key()
    if key_file.exists():
        data = base64.b64decode(key_file.read_text())
        key.id, key.seed = data[:8], data[8:]
    else:
        key_file.write_text(key.private)
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    name = f"anthology-android-{version}.apk"
    shutil.copyfile(apk, folder / name)
    content = (folder / name).read_bytes()
    comment = f"version:{version}"
    listed = {
        "format": 1,
        "version": version,
        "packages": [
            {
                "id": "android-apk",
                "purposes": ["install", "update"],
                "name": name,
                "size": len(content),
                "sha256": hashlib.sha256(content).hexdigest(),
                "signature": signature(key.private, content, comment),
            }
        ],
    }
    data = json.dumps(listed).encode()
    (folder / "packages.json").write_bytes(data)
    (folder / "packages.json.sig").write_text(signature(key.private, data, comment))
    return key.public


def create_app():
    from anthology.api import app as app_module
    from anthology.client_apps.service import ReleaseSource

    app = app_module.create_app()
    app.state.release_source = ReleaseSource(public_key=os.environ["ANTHOLOGY_PROOF_PUBLIC_KEY"])
    return app


if __name__ == "__main__":
    command, folder, version, apk, key_file = sys.argv[1:]
    if command != "publish":
        sys.exit(f"unknown command: {command}")
    print(publish(Path(folder), version, Path(apk), Path(key_file)))
