"""Release helpers (change first-release): the version check, the notes from the changelog and
the installation packages with pinned images; the packages of the desktop app and the checksums
(change desktop-app), and that the release workflow uploads them all; the signed list of them, the
release key and the jobs that may publish (change app-delivery)."""

import hashlib
import importlib.util
import json
import re
import shutil
import sys
import tarfile
from pathlib import Path

import pytest
import yaml
from release_signer import PASSWORD, Key

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("release_tool", ROOT / "tools/release/release.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)
spec = importlib.util.spec_from_file_location("sign_tool", ROOT / "tools/release/sign.py")
sign = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sign)
SIGNER = [sys.executable, str(Path(__file__).parent / "release_signer.py")]

# What `release.py check` reads besides the version files.
CHECKED = [
    "server/anthology/client_apps/release_key.py",
    "client/src-tauri/tauri.conf.json",
    "client/src-tauri/tauri.package.conf.json",
    ".github/workflows/desktop.yml",
    "tools/desktop-check/linux.sh",
]


def repository(folder: Path, key: str | None = None) -> Path:
    """A copy of what `check` reads, with ``key`` as the release key of server and app."""
    key = Key().public if key is None else key
    for name in [*tool.VERSION_FILES, *CHECKED]:
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target)
    release_key = folder / "server/anthology/client_apps/release_key.py"
    release_key.write_text(f"RELEASE_KEY: Final = {key!r}\n")
    updater(folder, pubkey=key, requireSignedVersion=True)
    return folder


def updater(folder: Path, name: str = "tauri.conf.json", **settings: object) -> None:
    """Set ``plugins.updater`` of a configuration of the app."""
    config = folder / "client/src-tauri" / name
    data = json.loads(config.read_text())
    plugin = data.setdefault("plugins", {}).setdefault("updater", {})
    plugin.update(settings)
    config.write_text(json.dumps(data))


def version_of(folder: Path) -> str:
    return tool.versions(folder)["package.json"]


def test_the_repository_versions_agree() -> None:
    assert len(set(tool.versions().values())) == 1


def test_a_tag_must_match_every_version(tmp_path: Path) -> None:
    repository(tmp_path)
    version = version_of(tmp_path)
    assert tool.check(f"v{version}", tmp_path) == []
    client = tmp_path / "client/package.json"
    data = json.loads(client.read_text())
    data["version"] = "9.9.9"
    client.write_text(json.dumps(data))

    assert tool.check(f"v{version}", tmp_path) == [
        f"client/package.json says 9.9.9, the tag v{version}"
    ]
    assert tool.check("0.1.0", tmp_path) == ["0.1.0 is not a version tag (v1.2.3 or v1.2.3-rc.1)"]


@pytest.mark.parametrize("name", ["client/src-tauri/Cargo.toml", "client/src-tauri/Cargo.lock"])
def test_a_tag_must_match_the_versions_of_the_desktop_app(tmp_path: Path, name: str) -> None:
    repository(tmp_path)
    version = version_of(tmp_path)
    changed = tmp_path / name
    own = f'name = "anthology"\nversion = "{version}"'
    text = changed.read_text()
    assert text.count(own) == 1
    changed.write_text(text.replace(own, 'name = "anthology"\nversion = "9.9.9"'))

    assert tool.check(f"v{version}", tmp_path) == [f"{name} says 9.9.9, the tag v{version}"]


def test_server_and_app_carry_the_same_key() -> None:
    config = json.loads((ROOT / "client/src-tauri/tauri.conf.json").read_text())

    assert config["plugins"]["updater"]["pubkey"] == tool.release_key()


@pytest.mark.parametrize(
    ("key", "problem"),
    [
        ("", "release_key.py: the public key is empty"),
        ("bm90IGEga2V5", "release_key.py: the public key is not a public key of minisign"),
        ("no base64 !", "release_key.py: the public key is "),
    ],
)
def test_a_tag_needs_a_release_key(tmp_path: Path, key: str, problem: str) -> None:
    repository(tmp_path, key)

    [found] = tool.check(f"v{version_of(tmp_path)}", tmp_path)

    assert found.startswith(problem)


def test_a_tag_needs_one_key_for_server_and_app(tmp_path: Path) -> None:
    repository(tmp_path)
    updater(tmp_path, pubkey=Key().public)

    assert tool.check_updater(tmp_path) == [
        "tauri.conf.json and release_key.py carry different public keys"
    ]


@pytest.mark.parametrize(
    ("settings", "problem"),
    [
        ({"requireSignedVersion": False}, "requireSignedVersion must be true"),
        ({"requireSignedVersion": "true"}, "requireSignedVersion must be true"),
        ({"dangerousInsecureTransportProtocol": True}, "dangerousInsecureTransportProtocol"),
        ({"dangerousAcceptInvalidCerts": True}, "dangerousAcceptInvalidCerts"),
        ({"dangerous-accept-invalid-hostnames": True}, "dangerous-accept-invalid-hostnames"),
        ({"allowDowngrades": True}, "allowDowngrades"),
        ({"windows": {"installerArgs": ["/X"]}}, "may only set installMode"),
    ],
)
def test_a_tag_refuses_a_weakened_updater(tmp_path: Path, settings: dict, problem: str) -> None:
    repository(tmp_path)
    updater(tmp_path, **settings)

    [found] = tool.check(f"v{version_of(tmp_path)}", tmp_path)

    assert problem in found


def test_other_configurations_leave_the_updater_alone(tmp_path: Path) -> None:
    repository(tmp_path)
    updater(tmp_path, "tauri.package.conf.json", pubkey=Key().public)

    assert tool.check_updater(tmp_path) == [
        "tauri.package.conf.json: plugins.updater.pubkey is not allowed"
    ]


@pytest.mark.parametrize(
    "option",
    [
        "--features proof",
        "--features=updater,proof",
        '-F "a proof"',
        "--all-features",
        "--features \\\n    proof",
    ],
)
@pytest.mark.parametrize("where", ["the workflow", "linux.sh"])
def test_a_release_package_never_has_the_proof(tmp_path: Path, where: str, option: str) -> None:
    repository(tmp_path)
    if where == "linux.sh":
        script = tmp_path / "tools/desktop-check/linux.sh"
        script.write_text(script.read_text() + f"\npnpm exec tauri build {option}\n")
    else:
        workflow = tmp_path / ".github/workflows/desktop.yml"
        text = workflow.read_text()
        assert "-- --locked" in text
        workflow.write_text(text.replace("-- --locked", f"-- --locked {option}", 1))

    [found] = tool.check_updater(tmp_path)

    assert found.endswith("builds release packages with the feature proof")


def test_the_proof_is_no_default_feature(tmp_path: Path) -> None:
    repository(tmp_path)
    cargo = tmp_path / "client/src-tauri/Cargo.toml"
    text = cargo.read_text()
    if "[features]" in text:
        text = re.sub(r"(?m)^\[features\]$", '[features]\ndefault = ["proof"]', text)
    else:
        text += '\n[features]\ndefault = ["proof"]\n'
    cargo.write_text(text)

    assert tool.check_updater(tmp_path) == ["Cargo.toml: the feature proof is a default feature"]


@pytest.mark.parametrize(
    ("version", "expected"),
    [("0.1.0", True), ("v1.0.0", False), ("1.1.0-rc.1", True), ("2.0.0", False)],
)
def test_prerelease(version: str, expected: bool) -> None:
    assert tool.prerelease(version) is expected


def test_notes_are_the_changelog_section(tmp_path: Path) -> None:
    (tmp_path / "CHANGELOG.md").write_text(
        "# Changelog\n\n## [Unreleased]\n\n## [1.1.0] - 2027-01-01\n\n### Added\n\n- Medleys\n\n"
        "## [0.1.0] - 2026-10-30\n\n### Added\n\n- Everything\n"
    )

    regular = tool.notes("v1.1.0", tmp_path)
    pre = tool.notes("0.1.0", tmp_path)

    assert regular == "### Added\n\n- Medleys\n"
    assert pre.startswith("> **Pre-release.**") and pre.endswith("- Everything\n")
    with pytest.raises(SystemExit):
        tool.notes("3.0.0", tmp_path)


def test_packages_pin_the_images(tmp_path: Path) -> None:
    compose, quadlet = tool.package("v0.1.0", tmp_path)

    with tarfile.open(compose) as tar:
        names = tar.getnames()
        compose_file = tar.extractfile("anthology-0.1.0-compose/compose.yaml").read().decode()
    with tarfile.open(quadlet) as tar:
        units = tar.getnames()
        server = tar.extractfile("anthology-0.1.0-quadlet/anthology-server.container").read()

    assert "anthology-0.1.0-compose/README.md" in names
    assert "anthology-server:0.1.0" in compose_file and "anthology-tagger:0.1.0" in compose_file
    # Optional services that this repository does not publish keep their tags.
    assert "anthology-audiveris:latest" in compose_file
    assert "anthology-0.1.0-quadlet/anthology.pod" in units
    assert b"Image=ghcr.io/anthology-music/anthology-server:0.1.0" in server


# As `desktop.yml` uploads them: one folder per system, with the names of the Tauri bundler.
BUILT = [
    "desktop-packages-linux/deb/Anthology_0.1.0_amd64.deb",
    "desktop-packages-linux/rpm/Anthology-0.1.0-1.x86_64.rpm",
    "desktop-packages-windows/Anthology_0.1.0_x64-setup.exe",
    "desktop-packages-macos/Anthology_0.1.0_universal.dmg",
    "desktop-packages-macos/Anthology_0.1.0_universal.app.tar.gz",
]
OFFERED = [
    "SHA256SUMS",
    "anthology-0.1.0-compose.tar.gz",
    "anthology-0.1.0-quadlet.tar.gz",
    "anthology-desktop-0.1.0-linux-x86_64.deb",
    "anthology-desktop-0.1.0-linux-x86_64.rpm",
    "anthology-desktop-0.1.0-macos-universal.app.tar.gz",
    "anthology-desktop-0.1.0-macos-universal.dmg",
    "anthology-desktop-0.1.0-windows-x86_64-setup.exe",
    "packages.json",
    "packages.json.sig",
]


def built(folder: Path, names: list[str]) -> Path:
    for name in names:
        file = folder / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(name)
    return folder


def release_step() -> str:
    workflow = (ROOT / ".github/workflows/images.yml").read_text(encoding="utf-8")
    return workflow[workflow.index("\n  release:\n") :]


def signed(desktop: Path, folder: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    """What the job `sign` does with the packages below ``desktop``; returns the public key."""
    key = Key()
    monkeypatch.setenv("TAURI_SIGNING_PRIVATE_KEY", key.private)
    monkeypatch.setenv("TAURI_SIGNING_PRIVATE_KEY_PASSWORD", PASSWORD)
    tool.desktop_packages("v0.1.0", desktop, folder)
    sign.sign("0.1.0", folder, key.public, SIGNER)
    return key.public


@pytest.mark.scenario("client-apps > Packages of the desktop app > Release with packages")
def test_a_release_offers_the_packages_and_their_checksums(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desktop = built(tmp_path / "desktop", BUILT)
    folder = tmp_path / "release"
    key = signed(desktop, tmp_path / "signed", monkeypatch)

    tool.assets("v0.1.0", folder, desktop, tmp_path / "signed")

    # The single signatures are not offered: the list holds them.
    assert sorted(file.name for file in folder.iterdir()) == OFFERED
    sums = dict(
        reversed(line.split("  ")) for line in (folder / "SHA256SUMS").read_text().splitlines()
    )
    assert sorted(sums) == OFFERED[1:]
    for name, digest in sums.items():
        assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == digest
    listed = json.loads((folder / "packages.json").read_bytes())
    assert sorted(entry["name"] for entry in listed["packages"]) == [
        name for name in OFFERED if name.startswith("anthology-desktop-")
    ]
    sign.check_signature(
        folder / "packages.json", (folder / "packages.json.sig").read_text(), key, "0.1.0"
    )
    # The workflow assembles this folder and uploads every file in it.
    step = release_step()
    assert 'release.py package "$TAG" "${{ runner.temp }}/assets"' in step
    assert '"${{ runner.temp }}/signed"' in step
    create = step[step.index('gh release create "$TAG"') :]
    assert '"${{ runner.temp }}"/assets/*\n' in create


@pytest.mark.parametrize("fault", ["changed package", "no list", "no signature"])
def test_a_release_needs_the_list_of_its_packages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    desktop = built(tmp_path / "desktop", BUILT)
    signed(desktop, tmp_path / "signed", monkeypatch)
    if fault == "changed package":
        (desktop / BUILT[0]).write_text("built again")
    else:
        name = "packages.json" if fault == "no list" else "packages.json.sig"
        (tmp_path / "signed" / name).unlink()

    with pytest.raises(SystemExit, match=r"packages\.json"):
        tool.assets("v0.1.0", tmp_path / "release", desktop, tmp_path / "signed")


@pytest.mark.parametrize(
    "names",
    [
        BUILT[1:],
        [*BUILT, "desktop-packages-linux/deb/Anthology_0.0.9_amd64.deb"],
        [BUILT[0].replace("0.1.0", "0.0.9"), *BUILT[1:]],
    ],
    ids=["missing", "two of a kind", "another version"],
)
def test_a_release_needs_exactly_its_own_packages(tmp_path: Path, names: list[str]) -> None:
    desktop = built(tmp_path / "desktop", names)

    with pytest.raises(SystemExit, match=r"expected one \*\.deb of 0\.1\.0"):
        tool.assets("v0.1.0", tmp_path / "release", desktop, tmp_path / "signed")


def workflow(name: str) -> dict:
    return yaml.safe_load((ROOT / ".github/workflows" / name).read_text(encoding="utf-8"))


def run(ref: str, *, pull_request: bool = False, failing: tuple[str, ...] = ()) -> dict[str, str]:
    """The result of every job of `images`, deciding each `if` as GitHub does: without a status
    function it includes success of every job before it."""
    jobs = workflow("images.yml")["jobs"]
    results: dict[str, str] = {}
    needs = {
        name: [job["needs"]] if isinstance(job.get("needs"), str) else job.get("needs", [])
        for name, job in jobs.items()
    }

    def ancestors(name: str) -> set[str]:
        return set(needs[name]).union(*(ancestors(before) for before in needs[name]))

    def decide(name: str) -> bool:
        condition = jobs[name].get("if", "success()")
        if not re.search(r"\b(success|failure|always|cancelled)\(", condition):
            condition = f"success() && ({condition})"
        python = condition.replace(
            "success()", str(all(results[a] == "success" for a in ancestors(name)))
        )
        python = python.replace("!cancelled()", "True").replace("always()", "True")
        python = python.replace("&&", " and ").replace("||", " or ")
        python = re.sub(r"!(?!=)", " not ", python)
        python = python.replace(
            "startsWith(github.ref, 'refs/tags/v')", str(ref.startswith("refs/tags/v"))
        )
        event = "pull_request" if pull_request else "push"
        python = python.replace("github.event_name", repr(event))
        python = python.replace("needs.changes.outputs.run", "'true'")
        python = re.sub(r"needs\.([\w-]+)\.result", lambda m: repr(results[m[1]]), python)
        return eval(" ".join(python.split()))  # noqa: S307

    while len(results) < len(jobs):
        for name in jobs:
            if name not in results and all(before in results for before in needs[name]):
                ran = decide(name)
                outcome = "failure" if name in failing else "success"
                results[name] = outcome if ran else "skipped"
    return results


TAG = "refs/tags/v0.2.0"


def test_a_tag_signs_publishes_and_releases() -> None:
    results = run(TAG)

    for job in ("version", "desktop", "sign", "publish", "release"):
        assert results[job] == "success", job


# A missing key stops `version` (release.py check) and, should it get that far, `sign`.
@pytest.mark.parametrize("failing", ["version", "desktop", "sign"])
def test_a_tag_publishes_nothing_without_signed_packages(failing: str) -> None:
    results = run(TAG, failing=(failing,))

    assert results["publish"] == results["release"] == "skipped"
    if failing != "sign":
        assert results["sign"] == "skipped"


def test_main_publishes_without_signing() -> None:
    results = run("refs/heads/main")

    assert results["publish"] == "success"
    assert results["desktop"] == results["sign"] == results["release"] == "skipped"


def test_a_pull_request_publishes_and_signs_nothing() -> None:
    results = run("refs/pull/1/merge", pull_request=True)

    assert results["build-pr"] == "success"
    for job in ("desktop", "sign", "publish", "release"):
        assert results[job] == "skipped", job


def test_only_the_job_sign_sees_the_private_key() -> None:
    for path in sorted((ROOT / ".github/workflows").glob("*.yml")):
        text = path.read_text(encoding="utf-8")
        assert "secrets: inherit" not in text, path.name
        for name, job in workflow(path.name)["jobs"].items():
            signs = (path.name, name) == ("images.yml", "sign")
            assert (job.get("environment") == "release") == signs, (path.name, name)
            assert ("secrets.TAURI_SIGNING" in json.dumps(job)) == signs, (path.name, name)
        # Not at the level of the workflow either.
        assert "secrets.TAURI_SIGNING" not in json.dumps(workflow(path.name).get("env", {}))


def test_the_job_that_signs_builds_nothing() -> None:
    job = workflow("images.yml")["jobs"]["sign"]
    steps = job["steps"]
    commands = [step["run"] for step in steps if "run" in step]

    assert "uses" not in job and "env" not in job
    assert commands[0] == "pnpm install --frozen-lockfile --ignore-scripts --filter client"
    assert [command.split()[1] for command in commands[1:]] == [
        "tools/release/release.py",
        "tools/release/sign.py",
    ]
    assert [sorted(step["env"]) for step in steps if "env" in step] == [
        ["TAURI_SIGNING_PRIVATE_KEY", "TAURI_SIGNING_PRIVATE_KEY_PASSWORD"]
    ]
    assert steps[-2]["run"].startswith("python3 tools/release/sign.py ")
    # No cache that another job could have filled.
    assert not any("actions/cache" in step.get("uses", "") for step in steps)
    for step in steps:
        if "setup-node" in step.get("uses", ""):
            assert step["with"]["package-manager-cache"] is False


def test_the_desktop_workflow_uploads_the_packages_of_every_system() -> None:
    workflow = (ROOT / ".github/workflows/desktop.yml").read_text(encoding="utf-8")

    assert "name: desktop-packages-linux\n" in workflow
    assert "name: desktop-packages-${{ matrix.system }}\n" in workflow
    for package in tool.PACKAGES:
        assert f"/{package.built}" in workflow, package.id
    assert "pattern: desktop-packages-*\n" in release_step()


def test_every_package_is_built_with_the_license_texts() -> None:
    config = json.loads((ROOT / "client/src-tauri/tauri.package.conf.json").read_text())
    workflow = (ROOT / ".github/workflows/desktop.yml").read_text(encoding="utf-8")
    linux = (ROOT / "tools/desktop-check/linux.sh").read_text(encoding="utf-8")

    assert sorted(config["bundle"]["resources"].values()) == [
        "LICENSE",
        "THIRD_PARTY_LICENSES.md",
        "THIRD_PARTY_NOTICES.txt",
    ]
    # Windows and macOS in the workflow, both Linux packages in linux.sh.
    for script, builds in ((workflow, 2), (linux, 1)):
        assert script.count("--config src-tauri/tauri.package.conf.json") == builds
        assert "--desktop-notices client/src-tauri/target/notices" in script
