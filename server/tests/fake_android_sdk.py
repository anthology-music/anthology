"""Stand-ins for ``zipalign``, ``apksigner``, ``aapt2`` and ``dexdump`` for the tests of
``tools/release/apk.py``: CI's server job has no Android SDK. They print what the real tools
printed for a build of the app (``fixtures/android_sdk``, build tools 36.0.0, signed with a
throwaway key), changed to what the stand-in ``.apk`` says about itself.

A stand-in ``.apk`` is a ZIP with ``fake.json`` and the assets of an interface; a keystore is
JSON with a password and the certificate it signs with. Each call is noted in ``FAKE_SDK_LOG``.
"""

import json
import os
import re
import shutil
import stat
import sys
import zipfile
from pathlib import Path

CAPTURED = Path(__file__).parent / "fixtures/android_sdk"
PACKAGE = "io.github.anthology_music.anthology"


def apk(
    path: Path,
    *,
    version: str = "0.1.1",
    code: int = 10199,
    assets: dict[str, str] | None = None,
    **facts: object,
) -> Path:
    """A stand-in of the release build; ``facts`` override what it says about itself."""
    about = {"package": PACKAGE, "version": version, "code": code, "debuggable": False}
    about |= {"proof": False, "signers": [], "v2": True, "v3": True}
    about |= facts
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("fake.json", json.dumps(about))
        for name, content in (assets or {"assets/index-Ab1.js": "const app = 1;"}).items():
            archive.writestr(name, content)
    return path


def about(path: str) -> dict:
    with zipfile.ZipFile(path) as archive:
        return json.loads(archive.read("fake.json"))


def captured(name: str) -> str:
    return (CAPTURED / name).read_text(encoding="utf-8")


def sign(arguments: list[str]) -> None:
    options = dict(zip(arguments[:-1:2], arguments[1:-1:2], strict=True))
    store = Path(options["--ks"])
    keystore = json.loads(store.read_bytes())
    variable = options["--ks-pass"].removeprefix("env:")
    if os.environ[variable] != keystore["password"]:
        # As talkative as a tool should not be, so that the redaction is tested.
        sys.exit(f"keystore password was incorrect: {os.environ[variable]}")
    source = arguments[-1]
    facts = about(source) | {"signers": [keystore["certificate"]]}
    with zipfile.ZipFile(source) as read, zipfile.ZipFile(options["--out"], "w") as written:
        for name in read.namelist():
            written.writestr(name, json.dumps(facts) if name == "fake.json" else read.read(name))


def verify(path: str) -> None:
    facts = about(path)
    if not facts["signers"]:
        print("DOES NOT VERIFY\nERROR: Missing META-INF/MANIFEST.MF")
        sys.exit(1)
    text = captured("apksigner.txt")
    for scheme in ("v2", "v3"):
        line = f"(APK Signature Scheme {scheme}): "
        text = text.replace(f"{line}true", f"{line}{str(facts[scheme]).lower()}")
    text = text.replace("Number of signers: 1", f"Number of signers: {len(facts['signers'])}")
    block = text[text.index("Signer #1") :]
    digest = re.search(r"Signer #1 certificate SHA-256 digest: (\w+)", block)[1]
    text = text[: text.index("Signer #1")]
    for number, certificate in enumerate(facts["signers"], 1):
        text += block.replace(digest, certificate).replace("#1", f"#{number}")
    print(text, end="")


def badging(path: str) -> None:
    facts = about(path)
    text = captured("badging.txt")
    for key, value in (
        ("name", facts["package"]),
        ("versionCode", facts["code"]),
        ("versionName", facts["version"]),
    ):
        text = re.sub(rf"(^package:.*? {key}=')[^']*", rf"\g<1>{value}", text, count=1)
    if facts["debuggable"]:
        text = text.replace(
            "targetSdkVersion:'37'", "targetSdkVersion:'37'\napplication-debuggable"
        )
    print(text, end="")


def dexdump(path: str) -> None:
    proof = about(path)["proof"]
    text = captured("dexdump.txt")
    if proof is None:
        text = text.replace("/BuildConfig;'", "/Gone;'")
    elif proof:
        start = text.index("'PROOF'")
        text = text[:start] + text[start:].replace(": false", ": true", 1)
    print(text, end="")


def main(tool: str, arguments: list[str]) -> None:
    store = arguments[arguments.index("--ks") + 1] if "--ks" in arguments else None
    with Path(os.environ["FAKE_SDK_LOG"]).open("a", encoding="utf-8") as log:
        call = {
            "tool": tool,
            "arguments": arguments,
            "secrets": sorted(name for name in os.environ if name.startswith("ANDROID_SIGNING")),
            "keystore_mode": stat.S_IMODE(os.stat(store).st_mode) if store else None,
        }
        log.write(json.dumps(call) + "\n")
    match tool, arguments:
        case "zipalign", [*_, source, target]:
            shutil.copyfile(source, target)
        case "apksigner", ["sign", *rest]:
            sign(rest)
        case "apksigner", ["verify", *_, path]:
            verify(path)
        case "aapt2", ["dump", "badging", path]:
            badging(path)
        case "dexdump", [path]:
            dexdump(path)
        case _:
            sys.exit(f"unexpected call: {tool} {arguments}")


def install(folder: Path) -> Path:
    """The stand-ins as programs in ``folder``, as the build tools are."""
    folder.mkdir(parents=True, exist_ok=True)
    for tool in ("zipalign", "apksigner", "aapt2", "dexdump"):
        program = folder / tool
        program.write_text(
            f"#!{sys.executable}\nimport sys\nsys.path.insert(0, {str(Path(__file__).parent)!r})\n"
            f"import fake_android_sdk\nfake_android_sdk.main({tool!r}, sys.argv[1:])\n"
        )
        program.chmod(0o755)
    return folder
