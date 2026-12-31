"""Signing and inspecting the Android app (change android-app): ``tools/release/apk.py``, with
stand-ins for the tools of the Android SDK that print what the real ones print
(``fake_android_sdk.py``) and throwaway keys."""

import base64
import importlib.util
import json
import re
import sys
from pathlib import Path

import fake_android_sdk as sdk
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/release"))
spec = importlib.util.spec_from_file_location("apk_tool", ROOT / "tools/release/apk.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)

VERSION = "0.1.1"
PROJECT = "a1" * 32
OTHER = "b2" * 32
PASSWORD = "throwaway-password"


def keystore(certificate: str = PROJECT, password: str = PASSWORD) -> str:
    content = json.dumps({"certificate": certificate, "password": password}).encode()
    # As `base64` writes it, in lines.
    return base64.encodebytes(content).decode()


@pytest.fixture
def tools(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("FAKE_SDK_LOG", str(tmp_path / "calls.jsonl"))
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path / "runner"))
    monkeypatch.delenv("ANDROID_SIGNING_KEYSTORE", raising=False)
    monkeypatch.delenv("ANDROID_SIGNING_PASSWORD", raising=False)
    (tmp_path / "runner").mkdir()
    monkeypatch.setattr(tool.android_key, "ANDROID_CERTIFICATE", PROJECT)
    return sdk.install(tmp_path / "build-tools")


def secrets(monkeypatch: pytest.MonkeyPatch, store: str | None = None) -> None:
    monkeypatch.setenv("ANDROID_SIGNING_KEYSTORE", store or keystore())
    monkeypatch.setenv("ANDROID_SIGNING_PASSWORD", PASSWORD)


def calls(tmp_path: Path) -> list[dict]:
    return [json.loads(line) for line in (tmp_path / "calls.jsonl").read_text().splitlines()]


def signed(tmp_path: Path, tools: Path, monkeypatch: pytest.MonkeyPatch, **facts) -> Path:
    """What the step "Sign the Android app" writes."""
    secrets(monkeypatch)
    unsigned = sdk.apk(tmp_path / "anthology-android-unsigned.apk", **facts)
    target = tmp_path / "android" / f"anthology-android-{VERSION}.apk"
    arguments = ["sign", str(unsigned), str(target), "--build-tools", str(tools)]
    assert tool.main(arguments) == 0
    return target


def inspect(apk: Path, tools: Path, *more: str) -> int:
    return tool.main(["inspect", str(apk), f"v{VERSION}", "--build-tools", str(tools), *more])


def test_a_signed_release_build_passes(
    tmp_path: Path, tools: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    apk = signed(tmp_path, tools, monkeypatch)

    assert inspect(apk, tools) == 0


@pytest.mark.scenario("client-apps > Package of the Android app > Wrong key")
def test_another_key_than_the_projects_stops(
    tmp_path: Path,
    tools: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    secrets(monkeypatch, keystore(OTHER))
    unsigned = sdk.apk(tmp_path / "unsigned.apk")
    apk = tmp_path / "signed.apk"
    assert tool.main(["sign", str(unsigned), str(apk), "--build-tools", str(tools)]) == 0

    # The step "Inspect the signed .apk" fails, and with it the job `sign`: nothing is published
    # without it (test_release_tool.py).
    assert inspect(apk, tools) == 1
    assert f"signed with another key than the project's: certificate {OTHER}" in (
        capsys.readouterr().err
    )


def test_a_given_fingerprint_is_taken_instead(
    tmp_path: Path, tools: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    apk = signed(tmp_path, tools, monkeypatch)
    monkeypatch.setattr(tool.android_key, "ANDROID_CERTIFICATE", "")
    colons = ":".join(re.findall("..", PROJECT)).upper()

    assert inspect(apk, tools, "--fingerprint", colons) == 0
    assert inspect(apk, tools, "--fingerprint", OTHER) == 1


@pytest.mark.parametrize("constant", ["", "a1", "not a fingerprint"])
def test_without_the_projects_fingerprint_nothing_passes(
    tmp_path: Path,
    tools: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    constant: str,
) -> None:
    apk = signed(tmp_path, tools, monkeypatch)
    monkeypatch.setattr(tool.android_key, "ANDROID_CERTIFICATE", constant)

    assert inspect(apk, tools) == 1
    assert "the certificate's fingerprint is " in capsys.readouterr().err


def test_an_unsigned_file_is_refused(
    tmp_path: Path, tools: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert inspect(sdk.apk(tmp_path / "unsigned.apk"), tools) == 1
    assert "not signed, or the signature is broken" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("facts", "problem"),
    [
        ({"proof": True}, "a build for the proof: BuildConfig.PROOF is true"),
        ({"proof": None}, "BuildConfig.PROOF is not to be found"),
        (
            {"assets": {"assets/public/assets/androidProof-Qx1.js": "export{}"}},
            "a build for the proof: the interface has",
        ),
        (
            # Whatever the bundler calls the chunk.
            {"assets": {"assets/public/assets/a1.js": "Object.assign(w,{anthologyProof:{}})"}},
            "a build for the proof: the interface has assets/public/assets/a1.js",
        ),
        ({"version": "0.1.0"}, "versionName is 0.1.0, not 0.1.1"),
        ({"code": 10198}, "versionCode is 10198, not 10199"),
        ({"package": "org.example.app"}, "the package is org.example.app, not "),
        ({"debuggable": True}, "the app is debuggable"),
    ],
)
def test_what_must_not_be_released_is_refused(
    tmp_path: Path,
    tools: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    facts: dict,
    problem: str,
) -> None:
    facts = dict(facts)
    assets = facts.pop("assets", None)
    secrets(monkeypatch)
    unsigned = sdk.apk(tmp_path / "unsigned.apk", assets=assets, **facts)
    apk = tmp_path / "signed.apk"
    assert tool.main(["sign", str(unsigned), str(apk), "--build-tools", str(tools)]) == 0

    assert inspect(apk, tools) == 1
    assert problem in capsys.readouterr().err


@pytest.mark.parametrize(
    ("facts", "problem"),
    [
        ({"v2": False}, "not signed with the APK Signature Scheme v2"),
        ({"v3": False}, "not signed with the APK Signature Scheme v3"),
        ({"signers": [PROJECT, OTHER]}, "not signed by exactly one signer"),
        ({"signers": [PROJECT, PROJECT]}, "not signed by exactly one signer"),
    ],
)
def test_the_signature_is_one_of_the_schemes_v2_and_v3(
    tmp_path: Path, tools: Path, capsys: pytest.CaptureFixture[str], facts: dict, problem: str
) -> None:
    apk = sdk.apk(tmp_path / "signed.apk", **{"signers": [PROJECT], **facts})

    assert inspect(apk, tools) == 1
    assert problem in capsys.readouterr().err


def test_every_reason_is_named(
    tmp_path: Path, tools: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    apk = sdk.apk(tmp_path / "a.apk", signers=[OTHER], proof=True, debuggable=True)

    assert inspect(apk, tools) == 1
    assert len(capsys.readouterr().err.splitlines()) == 3


def test_what_is_no_apk_is_refused(tmp_path: Path, tools: Path) -> None:
    broken = tmp_path / "broken.apk"
    broken.write_text("no zip")

    assert inspect(broken, tools) == 1


def test_the_key_stays_with_the_signer(
    tmp_path: Path, tools: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    signed(tmp_path, tools, monkeypatch)

    align, sign = calls(tmp_path)
    assert (align["tool"], align["secrets"]) == ("zipalign", [])
    assert (sign["tool"], sign["secrets"]) == ("apksigner", ["ANDROID_SIGNING_PASSWORD"])
    # The password by the name of its variable, the keystore in a file for its owner alone.
    assert "env:ANDROID_SIGNING_PASSWORD" in sign["arguments"]
    assert not any(PASSWORD in argument for argument in sign["arguments"])
    assert sign["keystore_mode"] == 0o600
    store = Path(sign["arguments"][sign["arguments"].index("--ks") + 1])
    assert store.is_relative_to(tmp_path / "runner")
    assert list((tmp_path / "runner").iterdir()) == []
    assert ["--v2-signing-enabled", "true"] == sign["arguments"][7:9]


def test_a_wrong_password_stops_without_leaving_or_printing_anything(
    tmp_path: Path,
    tools: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    secrets(monkeypatch, keystore(password="another"))
    unsigned = sdk.apk(tmp_path / "unsigned.apk")
    apk = tmp_path / "signed.apk"

    assert tool.main(["sign", str(unsigned), str(apk), "--build-tools", str(tools)]) == 1

    output = capsys.readouterr()
    assert "apksigner sign failed (1): keystore password was incorrect: ***" in output.err
    assert PASSWORD not in output.out + output.err
    assert not apk.exists() and list((tmp_path / "runner").iterdir()) == []


@pytest.mark.parametrize(
    ("variable", "value", "problem"),
    [
        ("ANDROID_SIGNING_KEYSTORE", "", "ANDROID_SIGNING_KEYSTORE is not set"),
        ("ANDROID_SIGNING_PASSWORD", "", "ANDROID_SIGNING_PASSWORD is not set"),
        ("ANDROID_SIGNING_KEYSTORE", "no Base64 !", "ANDROID_SIGNING_KEYSTORE is not Base64"),
    ],
)
def test_signing_needs_both_secrets(
    tmp_path: Path,
    tools: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    variable: str,
    value: str,
    problem: str,
) -> None:
    secrets(monkeypatch)
    monkeypatch.setenv(variable, value)
    unsigned = sdk.apk(tmp_path / "unsigned.apk")

    arguments = ["sign", str(unsigned), str(tmp_path / "signed.apk")]
    assert tool.main([*arguments, "--build-tools", str(tools)]) == 1
    assert problem in capsys.readouterr().err
    assert not (tmp_path / "signed.apk").exists()


def test_the_build_tools_of_the_sdk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANDROID_HOME", raising=False)
    with pytest.raises(tool.ApkError, match="ANDROID_HOME is not set"):
        tool.build_tools(None)
    monkeypatch.setenv("ANDROID_HOME", str(tmp_path))
    with pytest.raises(tool.ApkError, match=rf"no build tools {tool.BUILD_TOOLS}"):
        tool.build_tools(None)
    (tmp_path / "build-tools" / tool.BUILD_TOOLS).mkdir(parents=True)

    assert tool.build_tools(None) == tmp_path / "build-tools" / tool.BUILD_TOOLS


def test_what_the_inspection_looks_for_is_what_the_project_has() -> None:
    android = ROOT / "client/src-capacitor/android"
    gradle = (android / "app/build.gradle").read_text(encoding="utf-8")
    proof = (ROOT / "client/src/platform/androidProof.ts").read_text(encoding="utf-8")
    image = (ROOT / "tools/android-check/Containerfile").read_text(encoding="utf-8")

    package = tool.release.ANDROID_PACKAGE
    assert f"applicationId '{package}'" in gradle and f"namespace = '{package}'" in gradle
    assert "buildConfigField 'boolean', 'PROOF', \"$proof\"" in gradle
    assert f"{tool.PROOF_OBJECT.decode()}: {{" in proof
    assert (ROOT / f"client/src/platform/{tool.PROOF_CHUNK}.ts").is_file()
    assert f"'build-tools;{tool.BUILD_TOOLS}'" in image
