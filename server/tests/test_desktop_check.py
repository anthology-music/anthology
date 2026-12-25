"""The package check of the desktop app (change desktop-app, task 1.3): its copy of the server's
rule for the apps' origins, and that it leaves a trust store alone unless told otherwise."""

import importlib.util
from pathlib import Path

import pytest

from anthology.api.cors import APP_ORIGINS

TOOL = Path(__file__).resolve().parents[2] / "tools" / "desktop-check" / "check.py"
spec = importlib.util.spec_from_file_location("desktop_check", TOOL)
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


def test_the_check_applies_the_rule_of_the_server() -> None:
    assert check.APP_ORIGINS == APP_ORIGINS


@pytest.mark.parametrize("arguments", [[], ["--only", "https"]])
def test_https_needs_the_flag_that_allows_changing_the_trust_store(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], arguments: list[str]
) -> None:
    def forbidden(*_: object, **__: object) -> None:
        raise AssertionError("nothing may run without the flag")

    monkeypatch.setattr(check.subprocess, "run", forbidden)
    monkeypatch.setattr(check.subprocess, "Popen", forbidden)

    assert check.main(["--app", str(TOOL), *arguments]) == 1
    assert "--modify-trust-store" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("anchors", "command"),
    [
        ("etc/pki/ca-trust/source/anchors", "update-ca-trust"),
        ("etc/pki/trust/anchors", "update-ca-certificates"),
        (None, "update-ca-certificates"),
    ],
)
def test_the_trust_store_of_each_distribution(
    tmp_path: Path, anchors: str | None, command: str
) -> None:
    if anchors:
        (tmp_path / anchors).mkdir(parents=True)

    folder, add, _ = check.linux_trust_store(tmp_path)

    assert folder == (f"/{anchors}" if anchors else "/usr/local/share/ca-certificates")
    assert add == [command]
