"""Release helpers (change first-release): the version check, the notes from the changelog and
the installation packages with pinned images; the packages of the desktop app and the checksums
(change desktop-app), and that the release workflow uploads them all; the signed list of them, the
release key and the jobs that may publish (change app-delivery); the Android app: its version code,
its place in a release and the jobs that may sign it (change android-app, `apk.py` itself in
``test_release_apk.py``)."""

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
    "tools/release/android_key.py",
    ".github/workflows/android.yml",
    "client/src-capacitor/android/gradle.properties",
]
# A stand-in for the fingerprint of the project's Android certificate.
FINGERPRINT = ":".join(["AB"] * 32)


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
    android_key(folder, FINGERPRINT)
    return folder


def android_key(folder: Path, fingerprint: str) -> None:
    file = folder / "tools/release/android_key.py"
    file.write_text(f"ANDROID_CERTIFICATE: Final = {fingerprint!r}\n")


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


@pytest.mark.parametrize(
    ("version", "code"),
    [
        ("0.1.0", 10099),
        ("0.1.1", 10199),
        ("1.2.3", 1020399),
        ("1.2.3-rc.1", 1020301),
        ("1.2.3-rc.98", 1020398),
        ("0.98.98", 989899),
        ("12.0.0", 12000099),
    ],
)
def test_the_version_code(version: str, code: int) -> None:
    assert tool.version_code(version) == code


@pytest.mark.parametrize(
    "version",
    [
        "1.2",
        "1.2.3-rc",
        "1.2.3-rc.0",
        "1.2.3-rc.01",
        "1.2.3-rc.99",
        "1.2.3-rc.100",
        "1.2.3-beta.1",
        "1.99.0",
        "1.0.99",
        "v1.2.3",
    ],
)
def test_a_version_that_android_cannot_number(version: str) -> None:
    with pytest.raises(ValueError):
        tool.version_code(version)


def test_the_version_code_grows_from_the_first_candidate_to_the_next_release() -> None:
    order = ["0.1.0-rc.1", "0.1.0-rc.2", "0.1.0", "0.1.1-rc.1", "0.1.1", "0.2.0", "1.0.0"]

    codes = [tool.version_code(version) for version in order]

    assert codes == sorted(set(codes))


@pytest.mark.parametrize("name", ["package.json", "package-lock.json"])
def test_a_tag_must_match_the_versions_of_the_android_project(tmp_path: Path, name: str) -> None:
    repository(tmp_path)
    version = version_of(tmp_path)
    changed = tmp_path / "client/src-capacitor" / name
    data = json.loads(changed.read_text())
    data["version"] = "9.9.9"
    changed.write_text(json.dumps(data))

    assert tool.check(f"v{version}", tmp_path) == [
        f"client/src-capacitor/{name} says 9.9.9, the tag v{version}"
    ]


def test_a_tag_that_android_cannot_number_is_refused(tmp_path: Path) -> None:
    repository(tmp_path)

    problems = tool.check("v0.1.1-beta.1", tmp_path)

    assert "Android: 0.1.1-beta.1 is no version of the app (1.2.3 or 1.2.3-rc.1)" in problems


@pytest.mark.parametrize(
    ("fingerprint", "problem"),
    [
        ("", "empty (docs/releasing.md, The Android key)"),
        ("AB:CD", "not the SHA-256 fingerprint of a certificate"),
        ("ab" * 31, "not the SHA-256 fingerprint of a certificate"),
        ("zz" * 32, "not the SHA-256 fingerprint of a certificate"),
        ("AB:" * 31 + "A:B", "not the SHA-256 fingerprint of a certificate"),
    ],
)
def test_a_tag_needs_the_fingerprint_of_the_android_certificate(
    tmp_path: Path, fingerprint: str, problem: str
) -> None:
    repository(tmp_path)
    android_key(tmp_path, fingerprint)

    assert tool.check(f"v{version_of(tmp_path)}", tmp_path) == [
        f"android_key.py: the certificate's fingerprint is {problem}"
    ]


@pytest.mark.parametrize("value", [FINGERPRINT, "ab" * 32, "AB" * 32])
def test_the_forms_of_a_fingerprint(value: str) -> None:
    assert tool.certificate_fingerprint(value) == "ab" * 32


@pytest.mark.parametrize(
    "build",
    [
        "./gradlew -Pproof assembleRelease",
        "./gradlew -P proof assembleRelease",
        "./gradlew -Pproof=false assembleRelease",
        "./gradlew --project-prop proof assembleRelease",
        "ORG_GRADLE_PROJECT_proof=1 ./gradlew assembleRelease",
        "./gradlew -Dorg.gradle.project.proof=1 assembleRelease",
        "node scripts/android-client.mjs --proof",
        "ANTHOLOGY_PROOF=1 pnpm exec quasar build",
        "/work/tools/android-check/linux.sh apk",
        "./gradlew \\\n                -Pproof assembleRelease",
    ],
)
def test_the_release_apk_is_never_built_for_the_proof(tmp_path: Path, build: str) -> None:
    repository(tmp_path)
    workflow = tmp_path / ".github/workflows/android.yml"
    text = workflow.read_text()
    release = text.index("\n  release:\n")
    line = "./gradlew assembleRelease)"
    assert line in text[release:]
    workflow.write_text(text[:release] + text[release:].replace(line, f"{build})"))

    assert tool.check_updater(tmp_path) == [
        "android.yml, job release builds the release .apk for the proof"
    ]


def test_the_proof_is_no_property_of_the_project(tmp_path: Path) -> None:
    repository(tmp_path)
    properties = tmp_path / "client/src-capacitor/android/gradle.properties"
    properties.write_text(properties.read_text() + "proof=true\n")

    assert tool.check_updater(tmp_path) == ["gradle.properties sets the Gradle property proof"]


def test_a_release_needs_the_job_that_builds_the_apk(tmp_path: Path) -> None:
    repository(tmp_path)
    workflow = tmp_path / ".github/workflows/android.yml"
    workflow.write_text(workflow.read_text().replace("name: android-unsigned-apk", "name: apk"))

    assert tool.check_updater(tmp_path) == [
        "android.yml has no job with the artifact android-unsigned-apk"
    ]


def test_the_proofs_of_the_workflow_keep_the_property() -> None:
    build = workflow("android.yml")["jobs"]["emulator"]

    assert "linux.sh apk" in json.dumps(build)
    assert tool.check_android_builds() == []


# As `desktop.yml` uploads them: one folder per system, with the names of the Tauri bundler.
BUILT = [
    "desktop-packages-linux/deb/Anthology_0.1.0_amd64.deb",
    "desktop-packages-linux/rpm/Anthology-0.1.0-1.x86_64.rpm",
    "desktop-packages-windows/Anthology_0.1.0_x64-setup.exe",
    "desktop-packages-macos/Anthology_0.1.0_universal.dmg",
    "desktop-packages-macos/Anthology_0.1.0_universal.app.tar.gz",
]
# As the job `sign` uploads it, under its release name.
ANDROID = "anthology-android-0.1.0.apk"
OFFERED = [
    "SHA256SUMS",
    "anthology-0.1.0-compose.tar.gz",
    "anthology-0.1.0-quadlet.tar.gz",
    "anthology-android-0.1.0.apk",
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


def signed_apk(folder: Path, name: str = ANDROID) -> Path:
    """What the job `sign` hands on."""
    return built(folder, [name])


def release_step() -> str:
    workflow = (ROOT / ".github/workflows/images.yml").read_text(encoding="utf-8")
    return workflow[workflow.index("\n  release:\n") :]


def signed(desktop: Path, folder: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    """What the job `sign` does with the packages below ``desktop``; returns the public key."""
    key = Key()
    monkeypatch.setenv("TAURI_SIGNING_PRIVATE_KEY", key.private)
    monkeypatch.setenv("TAURI_SIGNING_PRIVATE_KEY_PASSWORD", PASSWORD)
    tool.app_packages("v0.1.0", desktop, signed_apk(folder.parent / "android"), folder)
    sign.sign("0.1.0", folder, key.public, SIGNER)
    return key.public


@pytest.mark.scenario("client-apps > Packages of the desktop app > Release with packages")
@pytest.mark.scenario("client-apps > Package of the Android app > Release with the Android package")
def test_a_release_offers_the_packages_and_their_checksums(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desktop = built(tmp_path / "desktop", BUILT)
    folder = tmp_path / "release"
    key = signed(desktop, tmp_path / "signed", monkeypatch)

    tool.assets("v0.1.0", folder, desktop, tmp_path / "android", tmp_path / "signed")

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
        name for name in OFFERED if name.startswith(("anthology-android-", "anthology-desktop-"))
    ]
    [android] = [entry for entry in listed["packages"] if entry["id"] == "android-apk"]
    assert android["purposes"] == ["install", "update"] and android["signature"]
    sign.check_signature(
        folder / "packages.json", (folder / "packages.json.sig").read_text(), key, "0.1.0"
    )
    # The workflow assembles this folder and uploads every file in it.
    step = release_step()
    assert 'release.py package "$TAG" "${{ runner.temp }}/assets"' in step
    assert '"${{ runner.temp }}/android" "${{ runner.temp }}/signed"' in step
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
        tool.assets(
            "v0.1.0", tmp_path / "release", desktop, tmp_path / "android", tmp_path / "signed"
        )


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
        tool.assets(
            "v0.1.0", tmp_path / "release", desktop, tmp_path / "android", tmp_path / "signed"
        )


@pytest.mark.parametrize(
    ("names", "message"),
    [
        ([], r"expected one \*\.apk of 0\.1\.0"),
        (["anthology-android-0.0.9.apk"], r"expected one \*\.apk of 0\.1\.0"),
        (["anthology-android-unsigned.apk"], "an unsigned package is never released"),
        ([ANDROID, "anthology-android-0.1.0-unsigned.apk"], "an unsigned package"),
    ],
    ids=["missing", "another version", "unsigned", "unsigned beside it"],
)
def test_a_release_takes_only_the_signed_apk(
    tmp_path: Path, names: list[str], message: str
) -> None:
    desktop = built(tmp_path / "desktop", BUILT)
    android = built(tmp_path / "android", names)
    android.mkdir(exist_ok=True)

    with pytest.raises(SystemExit, match=message):
        tool.app_packages("v0.1.0", desktop, android, tmp_path / "release")


def test_the_apk_comes_from_the_folder_of_the_signed_one(tmp_path: Path) -> None:
    desktop = built(tmp_path / "desktop", [*BUILT, "stray/anthology-android-0.1.0.apk"])
    android = signed_apk(tmp_path / "android")
    (android / ANDROID).write_text("signed")

    tool.app_packages("v0.1.0", desktop, android, tmp_path / "release")

    assert (tmp_path / "release" / ANDROID).read_text() == "signed"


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

    for job in ("version", "desktop", "android", "sign", "publish", "release"):
        assert results[job] == "success", job


# A missing key stops `version` (release.py check) and, should it get that far, `sign`.
@pytest.mark.parametrize("failing", ["version", "desktop", "android", "sign"])
def test_a_tag_publishes_nothing_without_signed_packages(failing: str) -> None:
    results = run(TAG, failing=(failing,))

    assert results["publish"] == results["release"] == "skipped"
    if failing != "sign":
        assert results["sign"] == "skipped"


def test_main_publishes_without_signing() -> None:
    results = run("refs/heads/main")

    assert results["publish"] == "success"
    assert results["desktop"] == results["android"] == results["sign"] == "skipped"
    assert results["release"] == "skipped"


def test_a_pull_request_publishes_and_signs_nothing() -> None:
    results = run("refs/pull/1/merge", pull_request=True)

    assert results["build-pr"] == "success"
    for job in ("desktop", "android", "sign", "publish", "release"):
        assert results[job] == "skipped", job


def test_only_the_job_sign_sees_the_private_key() -> None:
    for path in sorted((ROOT / ".github/workflows").glob("*.yml")):
        text = path.read_text(encoding="utf-8")
        assert "secrets: inherit" not in text, path.name
        for name, job in workflow(path.name)["jobs"].items():
            signs = (path.name, name) == ("images.yml", "sign")
            assert (job.get("environment") == "release") == signs, (path.name, name)
            for secret in ("secrets.TAURI_SIGNING", "secrets.ANDROID_SIGNING"):
                assert (secret in json.dumps(job)) == signs, (path.name, name, secret)
        # Not at the level of the workflow either.
        assert "secrets." not in json.dumps(workflow(path.name).get("env", {}))


def test_the_job_that_signs_builds_nothing() -> None:
    job = workflow("images.yml")["jobs"]["sign"]
    steps = job["steps"]
    commands = [step["run"] for step in steps if "run" in step]

    assert "uses" not in job and "env" not in job
    assert commands[0] == "pnpm install --frozen-lockfile --ignore-scripts --filter client"
    # The order of design decision 8: sign, inspect, then the signed list.
    assert [command.split()[1:3] for command in commands[1:]] == [
        ["tools/release/apk.py", "sign"],
        ["tools/release/apk.py", "inspect"],
        ["tools/release/release.py", "collect"],
        ["tools/release/sign.py", '"$GITHUB_REF_NAME"'],
    ]
    # Each secret is visible to the step that uses it alone.
    assert [(step["run"].split()[1:3], sorted(step["env"])) for step in steps if "env" in step] == [
        (
            ["tools/release/apk.py", "sign"],
            ["ANDROID_SIGNING_KEYSTORE", "ANDROID_SIGNING_PASSWORD"],
        ),
        (
            ["tools/release/sign.py", '"$GITHUB_REF_NAME"'],
            ["TAURI_SIGNING_PRIVATE_KEY", "TAURI_SIGNING_PRIVATE_KEY_PASSWORD"],
        ),
    ]
    # The release inspects against the project's certificate, not against one it is told.
    assert not any("--fingerprint" in command for command in commands)
    # No cache that another job could have filled.
    assert not any("actions/cache" in step.get("uses", "") for step in steps)
    for step in steps:
        if "setup-node" in step.get("uses", ""):
            assert step["with"]["package-manager-cache"] is False


def uploads(job: dict) -> dict[str, str]:
    return {
        step["with"]["name"]: step["with"]["path"].strip()
        for step in job["steps"]
        if "upload-artifact" in step.get("uses", "")
    }


def test_the_release_takes_the_signed_apk_and_no_other() -> None:
    jobs = workflow("images.yml")["jobs"]
    android = workflow("android.yml")["jobs"]["release"]

    assert jobs["android"]["uses"] == "./.github/workflows/android.yml"
    for job in ("sign", "publish", "release"):
        assert "android" in jobs[job]["needs"], job
    assert android["if"].startswith("github.ref_type == 'tag'")
    assert not any("actions/cache" in step.get("uses", "") for step in android["steps"])
    # One file, and nothing of the SDK.
    assert uploads(android) == {
        "android-unsigned-apk": "${{ runner.temp }}/unsigned/anthology-android-unsigned.apk"
    }
    assert uploads(jobs["sign"])["android-release-apk"] == (
        "${{ runner.temp }}/android/anthology-android-*.apk"
    )
    released = release_step()
    assert "name: android-release-apk\n" in released and "android-unsigned" not in released


def test_the_desktop_workflow_uploads_the_packages_of_every_system() -> None:
    workflow = (ROOT / ".github/workflows/desktop.yml").read_text(encoding="utf-8")

    assert "name: desktop-packages-linux\n" in workflow
    assert "name: desktop-packages-${{ matrix.system }}\n" in workflow
    for package in tool.PACKAGES:
        if package.id != "android-apk":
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
