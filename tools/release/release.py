"""Release helpers (change first-release; docs/releasing.md). Standard library only.

- ``check <tag>``: the tag (``v0.1.0``) must equal the version of the server, the client, the API
  types, the workspace and the desktop app (``Cargo.toml``, ``Cargo.lock``), and the desktop app
  must be able to trust the release (change app-delivery): server and app carry the same public
  key, the updater is not weakened and no release package has the feature ``proof``; exits 1
  otherwise.
- ``notes <version>``: the release notes, i.e. the version's section of ``CHANGELOG.md`` and, for a
  pre-release, the notice.
- ``prerelease <version>``: prints ``true`` or ``false`` (below 1.0.0 or with a suffix).
- ``collect <version> <folder> <desktop>``: the packages of the desktop app found below
  ``desktop`` (built by the workflow ``desktop``) into ``folder`` under their release names, as
  ``sign.py`` expects them.
- ``package <version> <folder> <desktop> <signed>``: everything the release page offers, into
  ``folder``: the installation packages for Compose and Quadlet with the image tags pinned to the
  version, the packages of the desktop app, the signed list of them (``packages.json`` and its
  signature, taken from ``signed``) and ``SHA256SUMS`` of all of them.
"""

import ast
import base64
import hashlib
import json
import re
import shutil
import sys
import tarfile
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VERSION_FILES = {
    "server/pyproject.toml": lambda text: tomllib.loads(text)["project"]["version"],
    "client/package.json": lambda text: json.loads(text)["version"],
    "packages/api-types/package.json": lambda text: json.loads(text)["version"],
    "package.json": lambda text: json.loads(text)["version"],
    "client/src-tauri/Cargo.toml": lambda text: tomllib.loads(text)["package"]["version"],
    "client/src-tauri/Cargo.lock": lambda text: next(
        package["version"]
        for package in tomllib.loads(text)["package"]
        if package["name"] == "anthology"
    ),
}


@dataclass(frozen=True)
class Package:
    """One package of the desktop app."""

    id: str
    # "install" (a user gets the app with it), "update" (the app replaces itself with it).
    purposes: tuple[str, ...]
    # How the workflow ``desktop`` names it, and what the release page calls it.
    built: str
    release: str

    def file_name(self, version: str) -> str:
        return self.release.format(version=version)


PACKAGES = (
    Package("linux-deb", ("install",), "*.deb", "anthology-desktop-{version}-linux-x86_64.deb"),
    Package("linux-rpm", ("install",), "*.rpm", "anthology-desktop-{version}-linux-x86_64.rpm"),
    Package(
        "windows-nsis",
        ("install", "update"),
        "*-setup.exe",
        "anthology-desktop-{version}-windows-x86_64-setup.exe",
    ),
    Package("macos-dmg", ("install",), "*.dmg", "anthology-desktop-{version}-macos-universal.dmg"),
    Package(
        "macos-update",
        ("update",),
        "*.app.tar.gz",
        "anthology-desktop-{version}-macos-universal.app.tar.gz",
    ),
    Package("android-apk", ("install", "update"), "*.apk", "anthology-android-{version}.apk"),
)
# The signed list of the packages (spec: client-apps, Signed packages).
PACKAGE_LIST = "packages.json"
CHECKSUMS = "SHA256SUMS"
# The images this repository publishes (optional services such as Audiveris keep their tags).
IMAGE = re.compile(r"(ghcr\.io/anthology-music/anthology-(?:server|tagger)):latest")
NOTICE = (
    "> **Pre-release.** Not meant for production use yet: the review of the license separation "
    "by an open-source license expert (ADR 0004) is pending. Installations that follow the "
    "`latest` image tag receive pre-releases while Anthology is below 1.0."
)
COMPOSE_README = """# Anthology {version} with Docker Compose or Podman Compose

    mkdir -p secrets && chmod 700 secrets && openssl rand -base64 32 > secrets/db_password
    docker compose up -d        # or: podman compose up -d

Then open http://localhost:8400 and create the first admin. The images are pinned to {version}.
Manual: https://anthology-music.github.io/anthology/v{minor}/
"""
QUADLET_README = """# Anthology {version} with Podman Quadlet (rootless)

    mkdir -p ~/.config/containers/systemd
    cp *.pod *.container *.volume ~/.config/containers/systemd/
    openssl rand -base64 32 | podman secret create anthology-db-password -
    systemctl --user daemon-reload && systemctl --user start anthology-pod

Then open http://localhost:8400 and create the first admin. The images are pinned to {version}.
Manual: https://anthology-music.github.io/anthology/v{minor}/
"""


def versions(root: Path = ROOT) -> dict[str, str]:
    return {
        name: read((root / name).read_text(encoding="utf-8"))
        for name, read in VERSION_FILES.items()
    }


def public_key(value: str) -> tuple[bytes, bytes]:
    """Key ID and Ed25519 key of a public key as ``tauri signer generate`` writes it; raises
    ``ValueError``."""
    if not value:
        raise ValueError("empty (docs/releasing.md, Once per repository)")
    lines = base64.b64decode(value, validate=True).decode().splitlines()
    if len(lines) != 2 or not lines[0].startswith("untrusted comment:"):
        raise ValueError("not a public key of minisign")
    data = base64.b64decode(lines[1], validate=True)
    if len(data) != 42 or data[:2] != b"Ed":
        raise ValueError("not a public key of minisign")
    return data[2:10], data[10:]


def release_key(root: Path = ROOT) -> str:
    """``RELEASE_KEY`` of the server, read without running its code."""
    path = root / "server/anthology/client_apps/release_key.py"
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.AnnAssign) and getattr(node.target, "id", None) == "RELEASE_KEY":
            value = ast.literal_eval(node.value)
            if isinstance(value, str):
                return value
    raise ValueError(f"{path} has no RELEASE_KEY")


# What the updater of the app may be configured with; any other switch that is set is refused,
# among them the ``dangerous…`` ones and ``allowDowngrades``.
UPDATER_KEYS = {"pubkey", "requireSignedVersion", "windows"}
# A build with the Cargo feature ``proof``: the option of ``tauri build`` or ``cargo`` (one value,
# quoted or not), every feature at once, or a configuration given inline.
PROOF_FEATURE = re.compile(
    r"""--all-features"""
    r"""|(?:--features|(?<![\w-])(?-i:-[fF]))[ =]+"""
    r"""(?:"[^"\n]*\bproof\b|'[^'\n]*\bproof\b|[\w,/-]*(?<![\w-])proof(?![\w.-]))"""
    r'|"features"\s*:\s*\[[^\]]*"proof"',
    re.IGNORECASE,
)


def check_updater(root: Path = ROOT) -> list[str]:
    """Why the app of this tree could not, or should not, trust a release (empty: nothing)."""
    problems = []
    app = root / "client/src-tauri"
    key = release_key(root)
    try:
        public_key(key)
    except ValueError as error:
        problems.append(f"release_key.py: the public key is {error}")
    config = json.loads((app / "tauri.conf.json").read_text(encoding="utf-8"))
    updater = config.get("plugins", {}).get("updater", {})
    if updater.get("pubkey") != key:
        problems.append("tauri.conf.json and release_key.py carry different public keys")
    if updater.get("requireSignedVersion") is not True:
        problems.append("tauri.conf.json: plugins.updater.requireSignedVersion must be true")
    for path in sorted(app.glob("tauri*.conf.json*")):
        other = json.loads(path.read_text(encoding="utf-8"))
        settings = other.get("plugins", {}).get("updater", {})
        if path.name != "tauri.conf.json":
            # Merged over the base configuration: they must leave the updater alone.
            allowed: set[str] = set()
        else:
            allowed = UPDATER_KEYS
        for name, value in settings.items():
            if name not in allowed and value not in (False, None, [], {}):
                problems.append(f"{path.name}: plugins.updater.{name} is not allowed")
        if "proof" in other.get("build", {}).get("features", []):
            problems.append(f"{path.name} builds with the feature proof")
    windows = updater.get("windows") or {}
    if set(windows) - {"installMode"}:
        problems.append("tauri.conf.json: plugins.updater.windows may only set installMode")
    cargo = tomllib.loads((app / "Cargo.toml").read_text(encoding="utf-8"))
    if "proof" in cargo.get("features", {}).get("default", []):
        problems.append("Cargo.toml: the feature proof is a default feature")
    return problems + check_release_builds(root)


def jobs(workflow: str) -> dict[str, str]:
    """The text of every job of a workflow, without its comments."""
    text = "".join(
        line for line in workflow.splitlines(keepends=True) if not line.lstrip().startswith("#")
    )
    body = text.split("\njobs:\n", 1)[1]
    return dict(re.findall(r"^  ([\w-]+):\n((?:(?:    .*)?\n)+)", body + "\n", re.M))


def check_release_builds(root: Path = ROOT) -> list[str]:
    """No job whose packages a release takes may build with the feature ``proof``, and nor may
    the script that builds the Linux packages."""
    workflow = (root / ".github/workflows/desktop.yml").read_text(encoding="utf-8")
    scripts = {
        f"desktop.yml, job {name}": text
        for name, text in jobs(workflow).items()
        if re.search(r"^ +name: desktop-packages-", text, re.M)
    }
    linux = (root / "tools/desktop-check/linux.sh").read_text(encoding="utf-8")
    scripts["tools/desktop-check/linux.sh"] = linux
    return [
        f"{where} builds release packages with the feature proof"
        for where, text in scripts.items()
        if PROOF_FEATURE.search(text.replace("\\\n", " "))
    ]


def check(tag: str, root: Path = ROOT) -> list[str]:
    """What stops the release of this tag (empty: nothing)."""
    if not re.fullmatch(r"v\d+\.\d+\.\d+(-[0-9A-Za-z.]+)?", tag):
        return [f"{tag} is not a version tag (v1.2.3 or v1.2.3-rc.1)"]
    wanted = tag[1:]
    return [
        f"{name} says {version}, the tag {tag}"
        for name, version in versions(root).items()
        if version != wanted
    ] + check_updater(root)


def prerelease(version: str) -> bool:
    match = re.fullmatch(r"v?(\d+)\.\d+\.\d+(.*)", version)
    return match is None or int(match.group(1)) < 1 or bool(match.group(2))


def notes(version: str, root: Path = ROOT) -> str:
    """The section ``## [version]`` of CHANGELOG.md (without its heading)."""
    version = version.removeprefix("v")
    text = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    match = re.search(rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|\Z)", text, re.S | re.M)
    if match is None:
        raise SystemExit(f"CHANGELOG.md has no section for {version}")
    body = match.group(1).strip()
    return f"{NOTICE}\n\n{body}\n" if prerelease(version) else f"{body}\n"


def pin(text: str, version: str) -> str:
    """Image references with ``:latest`` set to the release."""
    return IMAGE.sub(lambda match: f"{match.group(1)}:{version}", text)


def package(version: str, folder: Path, root: Path = ROOT) -> list[Path]:
    version = version.removeprefix("v")
    minor = ".".join(version.split(".")[:2])
    folder.mkdir(parents=True, exist_ok=True)
    built = []
    with tempfile.TemporaryDirectory() as work:
        compose = Path(work) / f"anthology-{version}-compose"
        compose.mkdir()
        (compose / "compose.yaml").write_text(
            pin((root / "deploy/compose.yaml").read_text(encoding="utf-8"), version)
        )
        (compose / "README.md").write_text(COMPOSE_README.format(version=version, minor=minor))
        quadlet = Path(work) / f"anthology-{version}-quadlet"
        quadlet.mkdir()
        for unit in sorted((root / "deploy/quadlet").iterdir()):
            if unit.is_file():
                (quadlet / unit.name).write_text(pin(unit.read_text(encoding="utf-8"), version))
        (quadlet / "README.md").write_text(QUADLET_README.format(version=version, minor=minor))
        for source in (compose, quadlet):
            archive = folder / f"{source.name}.tar.gz"
            with tarfile.open(archive, "w:gz") as tar:
                tar.add(source, arcname=source.name)
            built.append(archive)
    return built


def desktop_packages(version: str, source: Path, folder: Path) -> list[Path]:
    """Copy the one package of each kind below ``source`` to ``folder``; a missing one, a second
    one or one of another version stops the release."""
    version = version.removeprefix("v")
    folder.mkdir(parents=True, exist_ok=True)
    copied = []
    for package in PACKAGES:
        found = sorted(source.rglob(package.built))
        if len(found) != 1 or version not in found[0].name:
            names = ", ".join(path.name for path in found) or "none"
            raise SystemExit(
                f"expected one {package.built} of {version} below {source}, found: {names}"
            )
        copied.append(Path(shutil.copyfile(found[0], folder / package.file_name(version))))
    return copied


def sha256(file: Path) -> str:
    with file.open("rb") as content:
        return hashlib.file_digest(content, "sha256").hexdigest()


def package_list(
    version: str,
    folder: Path,
    signatures: dict[str, str],
    packages: list[Package] | tuple[Package, ...] = PACKAGES,
) -> dict:
    """The content of ``packages.json`` for the packages below ``folder``; ``signatures`` holds
    that of each update file, by package ID."""
    entries = []
    for package in packages:
        file = folder / package.file_name(version)
        entry = {
            "id": package.id,
            "purposes": list(package.purposes),
            "name": file.name,
            "size": file.stat().st_size,
            "sha256": sha256(file),
        }
        if "update" in package.purposes:
            entry["signature"] = signatures[package.id]
        entries.append(entry)
    return {"format": 1, "version": version, "packages": entries}


def signed_list(version: str, signed: Path, folder: Path) -> list[Path]:
    """Copy the signed list to ``folder`` and check that it names exactly the packages there;
    ``sign.py`` has checked its signatures."""
    copied = []
    for name in (PACKAGE_LIST, f"{PACKAGE_LIST}.sig"):
        if not (signed / name).is_file():
            raise SystemExit(f"no {name} below {signed}")
        copied.append(Path(shutil.copyfile(signed / name, folder / name)))
    data = json.loads(copied[0].read_bytes())
    signatures = {entry.get("id"): entry.get("signature") for entry in data.get("packages", [])}
    if data != package_list(version, folder, signatures):
        raise SystemExit(f"{PACKAGE_LIST} does not match the packages of {version}")
    return copied


def checksums(files: list[Path], folder: Path) -> Path:
    """``SHA256SUMS`` in the format of ``sha256sum --check``."""
    lines = []
    for file in sorted(files):
        lines.append(f"{sha256(file)}  {file.name}\n")
    target = folder / CHECKSUMS
    target.write_text("".join(lines))
    return target


def assets(
    version: str, folder: Path, desktop: Path, signed: Path, root: Path = ROOT
) -> list[Path]:
    """Every file the release page offers."""
    files = package(version, folder, root)
    files += desktop_packages(version, desktop, folder)
    files += signed_list(version.removeprefix("v"), signed, folder)
    return [*files, checksums(files, folder)]


def main(argv: list[str]) -> int:
    match argv:
        case ["check", tag]:
            problems = check(tag)
            for problem in problems:
                print(problem, file=sys.stderr)
            return 1 if problems else 0
        case ["notes", version]:
            sys.stdout.write(notes(version))
            return 0
        case ["prerelease", version]:
            print("true" if prerelease(version) else "false")
            return 0
        case ["collect", version, folder, desktop]:
            for file in desktop_packages(version, Path(desktop), Path(folder)):
                print(file)
            return 0
        case ["package", version, folder, desktop, signed]:
            for file in assets(version, Path(folder), Path(desktop), Path(signed)):
                print(file)
            return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
