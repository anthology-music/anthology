"""Release helpers (change first-release): the version check, the notes from the changelog and
the installation packages with pinned images; the packages of the desktop app and the checksums
(change desktop-app), and that the release workflow uploads them all."""

import hashlib
import importlib.util
import json
import re
import shutil
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("release_tool", ROOT / "tools/release/release.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


def test_the_repository_versions_agree() -> None:
    assert len(set(tool.versions().values())) == 1


def test_a_tag_must_match_every_version(tmp_path: Path) -> None:
    for name in tool.VERSION_FILES:
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target)
    version = tool.versions(tmp_path)["package.json"]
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
    for file in tool.VERSION_FILES:
        target = tmp_path / file
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / file, target)
    version = tool.versions(tmp_path)["package.json"]
    changed = tmp_path / name
    own = f'name = "anthology"\nversion = "{version}"'
    text = changed.read_text()
    assert text.count(own) == 1
    changed.write_text(text.replace(own, 'name = "anthology"\nversion = "9.9.9"'))

    assert tool.check(f"v{version}", tmp_path) == [f"{name} says 9.9.9, the tag v{version}"]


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
]
OFFERED = [
    "SHA256SUMS",
    "anthology-0.1.0-compose.tar.gz",
    "anthology-0.1.0-quadlet.tar.gz",
    "anthology-desktop-0.1.0-linux-x86_64.deb",
    "anthology-desktop-0.1.0-linux-x86_64.rpm",
    "anthology-desktop-0.1.0-macos-universal.dmg",
    "anthology-desktop-0.1.0-windows-x86_64-setup.exe",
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


@pytest.mark.scenario("client-apps > Packages of the desktop app > Release with packages")
def test_a_release_offers_the_packages_and_their_checksums(tmp_path: Path) -> None:
    desktop = built(tmp_path / "desktop", BUILT)
    folder = tmp_path / "release"

    tool.assets("v0.1.0", folder, desktop)

    assert sorted(file.name for file in folder.iterdir()) == OFFERED
    sums = dict(
        reversed(line.split("  ")) for line in (folder / "SHA256SUMS").read_text().splitlines()
    )
    assert sorted(sums) == OFFERED[1:]
    for name, digest in sums.items():
        assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == digest
    # The workflow assembles this folder and uploads every file in it.
    step = release_step()
    assert 'release.py package "$TAG" "${{ runner.temp }}/assets"' in step
    create = step[step.index('gh release create "$TAG"') :]
    assert '"${{ runner.temp }}"/assets/*\n' in create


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
        tool.assets("v0.1.0", tmp_path / "release", desktop)


def test_a_release_waits_for_the_desktop_app() -> None:
    workflow = (ROOT / ".github/workflows/images.yml").read_text(encoding="utf-8")
    jobs = dict(
        re.findall(r"^  ([a-z-]+):\n((?:    .*\n|\n)+)", workflow.split("\njobs:\n")[1], re.M)
    )

    assert "uses: ./.github/workflows/desktop.yml" in jobs["desktop"]
    for job in ("publish", "release"):
        assert re.search(r"needs: \[[^\]]*\bdesktop\b", jobs[job]), job
    # On main the desktop job is skipped, and the images are published all the same.
    assert "!cancelled()" in jobs["publish"]
    assert "needs.desktop.result == 'skipped'" in jobs["publish"]


def test_the_desktop_workflow_uploads_the_packages_of_every_system() -> None:
    workflow = (ROOT / ".github/workflows/desktop.yml").read_text(encoding="utf-8")

    assert "name: desktop-packages-linux\n" in workflow
    assert "name: desktop-packages-${{ matrix.system }}\n" in workflow
    for pattern in tool.DESKTOP_PACKAGES:
        assert f"/{pattern}" in workflow, pattern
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
