"""Sign the Android app and inspect the result (change android-app). Standard library only.

    python3 tools/release/apk.py sign <unsigned> <signed> [--build-tools <folder>]
    python3 tools/release/apk.py inspect <apk> <version> [--fingerprint <SHA-256>]
                                         [--build-tools <folder>]

``sign`` aligns the file (``zipalign``) and signs it with the APK Signature Scheme v2 and v3
(``apksigner``). The keystore (PKCS12 with one key, in Base64) and its password come only from
the environment variables ``ANDROID_SIGNING_KEYSTORE`` and ``ANDROID_SIGNING_PASSWORD``. The
keystore is written to a folder of its own below ``RUNNER_TEMP`` that is removed again; the
password reaches ``apksigner`` by the name of its variable, never as an argument.

``inspect`` refuses an ``.apk`` that the project must not release: signed by another
certificate than the one of ``android_key.py`` (``--fingerprint`` names another one, for checks
with a key made on the spot), with more than one signer or without v2 and v3, another package
name, version or version code, debuggable, or a build for the proof. It exits with 1 and names
every reason.

The tools are those of the Android SDK's build tools, by default ``$ANDROID_HOME/build-tools/``
in the version the project builds with.
"""

import argparse
import base64
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import android_key
import release

KEYSTORE = "ANDROID_SIGNING_KEYSTORE"
PASSWORD = "ANDROID_SIGNING_PASSWORD"  # noqa: S105 (the name, not the secret)
# The same as tools/android-check/Containerfile installs; GitHub's runners have it too.
BUILD_TOOLS = "36.0.0"
# What the proof build has and a release never has: the property in the generated class of the
# app, and the chunk of the interface that the proof drives (client/src/platform/androidProof.ts).
BUILD_CONFIG = f"L{release.ANDROID_PACKAGE.replace('.', '/')}/BuildConfig;"
PROOF_CHUNK = "androidProof"
PROOF_OBJECT = b"anthologyProof"


class ApkError(Exception):
    pass


def build_tools(folder: str | None) -> Path:
    if folder:
        return Path(folder)
    home = os.environ.get("ANDROID_HOME")
    if not home:
        raise ApkError("ANDROID_HOME is not set")
    found = Path(home) / "build-tools" / BUILD_TOOLS
    if not found.is_dir():
        raise ApkError(f"the Android SDK has no build tools {BUILD_TOOLS}: {found}")
    return found


def run(command: list[str], environment: dict[str, str]) -> str:
    """The standard output of a tool of the SDK; its failure as ``ApkError``."""
    result = subprocess.run(  # noqa: S603
        command,
        env=environment,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=600,
    )
    if result.returncode != 0:
        output = (result.stderr or result.stdout).strip()[-2000:]
        for secret in (environment.get(PASSWORD), os.environ.get(KEYSTORE)):
            if secret:
                output = output.replace(secret, "***")
        name = Path(command[0]).name
        raise ApkError(f"{name} {command[1]} failed ({result.returncode}): {output}")
    return result.stdout


def without_secrets() -> dict[str, str]:
    return {name: value for name, value in os.environ.items() if name not in (KEYSTORE, PASSWORD)}


def sign(unsigned: Path, signed: Path, tools: Path) -> None:
    for name in (KEYSTORE, PASSWORD):
        if not os.environ.get(name):
            raise ApkError(f"{name} is not set")
    try:
        keystore = base64.b64decode("".join(os.environ[KEYSTORE].split()), validate=True)
    except ValueError:
        raise ApkError(f"{KEYSTORE} is not Base64") from None
    if unsigned.resolve() == signed.resolve():
        raise ApkError("the signed file needs a name of its own")
    signed.parent.mkdir(parents=True, exist_ok=True)
    signed.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(dir=os.environ.get("RUNNER_TEMP")) as work:
        aligned = Path(work) / "aligned.apk"
        run(
            [str(tools / "zipalign"), "-f", "-P", "16", "4", str(unsigned), str(aligned)],
            without_secrets(),
        )
        store = Path(work) / "keystore.p12"
        # Readable by its owner alone from the start; the folder is removed with it.
        with os.fdopen(os.open(store, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
            file.write(keystore)
        run(
            [
                str(tools / "apksigner"),
                "sign",
                "--ks",
                str(store),
                "--ks-pass",
                f"env:{PASSWORD}",
                "--v1-signing-enabled",
                "false",
                "--v2-signing-enabled",
                "true",
                "--v3-signing-enabled",
                "true",
                "--v4-signing-enabled",
                "false",
                "--out",
                str(signed),
                str(aligned),
            ],
            {**without_secrets(), PASSWORD: os.environ[PASSWORD]},
        )


def signature_problems(apk: Path, fingerprint: str, tools: Path) -> list[str]:
    try:
        output = run(
            [str(tools / "apksigner"), "verify", "--verbose", "--print-certs", str(apk)],
            without_secrets(),
        )
    except ApkError as error:
        return [f"not signed, or the signature is broken: {error}"]
    lines = output.splitlines()
    problems = [
        f"not signed with the APK Signature Scheme {scheme}"
        for scheme in ("v2", "v3")
        if f"Verified using {scheme} scheme (APK Signature Scheme {scheme}): true" not in lines
    ]
    if "Number of signers: 1" not in lines:
        problems.append("not signed by exactly one signer")
    found = re.findall(r"certificate SHA-256 digest: ([0-9a-f]+)$", output, re.M)
    if set(found) != {fingerprint}:
        named = ", ".join(sorted(set(found))) or "none"
        problems.append(f"signed with another key than the project's: certificate {named}")
    return problems


def manifest_problems(apk: Path, version: str, tools: Path) -> list[str]:
    output = run([str(tools / "aapt2"), "dump", "badging", str(apk)], without_secrets())
    match = re.search(
        r"^package: name='([^']*)' versionCode='([^']*)' versionName='([^']*)'", output
    )
    if match is None:
        return ["aapt2 shows no package name and version"]
    problems = []
    name, code, named = match.groups()
    if name != release.ANDROID_PACKAGE:
        problems.append(f"the package is {name}, not {release.ANDROID_PACKAGE}")
    if named != version:
        problems.append(f"versionName is {named}, not {version}")
    wanted = str(release.version_code(version))
    if code != wanted:
        problems.append(f"versionCode is {code}, not {wanted}")
    if re.search(r"^application-debuggable$", output, re.M):
        problems.append("the app is debuggable")
    return problems


def proof_values(dump: str) -> list[str]:
    """The values of ``BuildConfig.PROOF`` in what ``dexdump`` prints."""
    values, inside, field = [], False, False
    for line in dump.splitlines():
        key, _, value = (part.strip() for part in line.partition(":"))
        if key == "Class descriptor":
            inside = value == f"'{BUILD_CONFIG}'"
        elif inside and key == "name":
            field = value == "'PROOF'"
        elif inside and field and key == "value":
            values.append(value)
            field = False
    return values


def proof_problems(apk: Path, tools: Path) -> list[str]:
    problems = []
    values = proof_values(run([str(tools / "dexdump"), str(apk)], without_secrets()))
    if not values:
        # A build that removes or renames the class must not pass unnoticed.
        problems.append("BuildConfig.PROOF is not to be found: this cannot be told a release")
    elif set(values) != {"false"}:
        problems.append("a build for the proof: BuildConfig.PROOF is true")
    with zipfile.ZipFile(apk) as archive:
        marked = [
            name
            for name in archive.namelist()
            if name.startswith("assets/")
            and (PROOF_CHUNK in Path(name).name or PROOF_OBJECT in archive.read(name))
        ]
    if marked:
        problems.append(f"a build for the proof: the interface has {', '.join(marked)}")
    return problems


def inspect(apk: Path, version: str, fingerprint: str, tools: Path) -> list[str]:
    """Why this ``.apk`` must not be released as ``version`` (empty: nothing)."""
    try:
        return (
            signature_problems(apk, fingerprint, tools)
            + manifest_problems(apk, version, tools)
            + proof_problems(apk, tools)
        )
    except (ApkError, zipfile.BadZipFile) as error:
        return [str(error)]


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    signing = commands.add_parser("sign")
    signing.add_argument("unsigned", type=Path)
    signing.add_argument("signed", type=Path)
    inspecting = commands.add_parser("inspect")
    inspecting.add_argument("apk", type=Path)
    inspecting.add_argument("version")
    inspecting.add_argument("--fingerprint")
    for command in (signing, inspecting):
        command.add_argument("--build-tools")
    arguments = parser.parse_args(argv)
    try:
        tools = build_tools(arguments.build_tools)
        if arguments.command == "sign":
            sign(arguments.unsigned, arguments.signed, tools)
            print(f"signed: {arguments.signed}")
            return 0
        fingerprint = release.certificate_fingerprint(
            android_key.ANDROID_CERTIFICATE
            if arguments.fingerprint is None
            else arguments.fingerprint
        )
        problems = inspect(arguments.apk, arguments.version.removeprefix("v"), fingerprint, tools)
    except ValueError as error:
        problems = [f"the certificate's fingerprint is {error}"]
    except (ApkError, OSError, subprocess.TimeoutExpired) as error:
        problems = [str(error)]
    subject = f"{arguments.apk}: " if arguments.command == "inspect" else ""
    for problem in problems:
        print(f"{subject}{problem}", file=sys.stderr)
    if not problems:
        print(f"inspected: {arguments.apk}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
