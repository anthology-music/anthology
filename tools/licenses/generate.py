"""Third-party licenses of the server, the client, the desktop and the Android app (ADR 0004,
ADR 0025, ADR 0028).

Writes sections 1 (server), 2 (client), 3 (desktop app), 4 (Android app) and 8 (license texts) of
``THIRD_PARTY_LICENSES.md`` between their markers:
- the server's production dependencies, walked from ``server/uv.lock`` (no development groups),
  with license and URL read by ``importlib.metadata`` in the server environment;
- the client's production dependencies from ``pnpm licenses list --prod --json``;
- the crates linked into the desktop app, on every system it is built for, from ``cargo
  metadata`` (``Cargo.lock`` names no licenses). Without Rust installed, section 3 is left as it
  is and the rest is checked; ``--require-desktop`` (CI) fails instead.
- what the Android app's release build contains: the Maven modules that Gradle locked for
  ``releaseRuntimeClasspath`` (``app/gradle.lockfile``; licenses from their POMs, read from the
  cache ``.cache/licenses`` or Google's and Maven Central's repositories) and the production
  packages of ``src-capacitor/package-lock.json``. It needs no Android SDK. Without the lock file
  or the repositories, section 4 is left as it is; ``--require-android`` (CI) fails instead.

``--check`` fails when the file would change, or when a dependency has a copyleft (GPL, LGPL,
AGPL, SSPL, EUPL) or an unknown license and is not listed with a reason in ``exceptions.toml``.
A license with a choice (``MIT OR LGPL-2.1``) is fine if one of the choices is.
``--texts DIR`` copies every dependency's license files to ``DIR`` (the server image ships them).
``--android-notices DIR --artifacts LIST`` writes what the ``.apk`` ships: ``LICENSE``,
``THIRD_PARTY_LICENSES.md`` and the license texts of everything in it. ``LIST`` has a line
``group:artifact:version<TAB>path`` for every jar and aar of the build (app/build.gradle). A
module of Apache-2.0 without a license file gets the standard text (``texts/``), and its NOTICE
if it has one; a component without any text fails. ``--check-apk APK`` checks a built app.
``--desktop-notices FILE`` only writes the license texts of the desktop app (client and crates)
into one file, which every package of the app ships; a component without a license file is
listed there, and on stderr, by name. It needs no server environment.

Run it with the server environment's Python: ``cd server && uv run python ../tools/licenses/
generate.py [--check] [--texts DIR]``. Standard library only.
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from dataclasses import replace as replace_fields
from importlib import metadata
from io import BytesIO
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
FILE = ROOT / "THIRD_PARTY_LICENSES.md"
LOCK = ROOT / "server" / "uv.lock"
CARGO_MANIFEST = ROOT / "client" / "src-tauri" / "Cargo.toml"
# The systems the desktop app is built for: each has crates of its own.
CARGO_TARGETS = (
    "x86_64-unknown-linux-gnu",
    "x86_64-pc-windows-msvc",
    "x86_64-apple-darwin",
    "aarch64-apple-darwin",
)
CAPACITOR = ROOT / "client" / "src-capacitor"
GRADLE_LOCK = CAPACITOR / "android" / "app" / "gradle.lockfile"
NPM_LOCK = CAPACITOR / "package-lock.json"
# The repositories of the Android build, in its order, and where their POMs are kept.
MAVEN = ("https://dl.google.com/android/maven2", "https://repo1.maven.org/maven2")
POMS = ROOT / ".cache" / "licenses" / "maven"
EXCEPTIONS = Path(__file__).with_name("exceptions.toml")
COPYLEFT = re.compile(
    r"\b(A?GPL|LGPL|SSPL|EUPL)\b|GNU (Affero |Lesser |Library )?General Public", re.I
)
LICENSE_FILES = re.compile(r"^(LICEN[CS]E|COPYING|NOTICE|AUTHORS)", re.I)
# A file that holds the license itself, not only a notice or a list of authors.
LICENSE_TEXT = re.compile(r"^(LICEN[CS]E|COPYING)", re.I)
# Texts for components that bring none: of a license by its SPDX identifier, or of one version of
# a component, which is read again with the next one.
TEXTS = Path(__file__).with_name("texts")
STANDARD_TEXTS = ("Apache-2.0",)
APK_FOLDER = "assets/public/licenses"
APK_FILES = ("LICENSE", "THIRD_PARTY_LICENSES.md", "THIRD_PARTY_NOTICES.txt")
# Trove classifiers that name a license, mapped to SPDX.
CLASSIFIERS = {
    "MIT License": "MIT",
    "BSD License": "BSD",
    "Apache Software License": "Apache-2.0",
    "Python Software Foundation License": "PSF-2.0",
    "ISC License (ISCL)": "ISC",
    "Mozilla Public License 2.0 (MPL 2.0)": "MPL-2.0",
    "The Unlicense (Unlicense)": "Unlicense",
}


@dataclass(frozen=True)
class Package:
    name: str
    version: str
    license: str
    url: str
    files: tuple[Path, ...] = ()


def _normal(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


# --- server -------------------------------------------------------------------------------------


def server_packages() -> list[Package]:
    lock = tomllib.loads(LOCK.read_text(encoding="utf-8"))
    packages = {_normal(package["name"]): package for package in lock["package"]}
    wanted: dict[str, None] = {}
    stack = [(dependency, ()) for dependency in packages["anthology"].get("dependencies", [])]
    seen: set[tuple[str, tuple[str, ...]]] = set()
    while stack:
        dependency, _ = stack.pop()
        name = _normal(dependency["name"])
        extras = tuple(dependency.get("extra", ()))
        if (name, extras) in seen:
            continue
        seen.add((name, extras))
        if dependency.get("marker") and not _installed(name):
            continue  # for another platform (e.g. Windows only)
        wanted[name] = None
        package = packages[name]
        children = list(package.get("dependencies", []))
        for extra in extras:
            children += package.get("optional-dependencies", {}).get(extra, [])
        stack.extend((child, ()) for child in children)
    return sorted((_server_package(name) for name in wanted), key=lambda p: p.name.lower())


def _installed(name: str) -> bool:
    try:
        metadata.distribution(name)
    except metadata.PackageNotFoundError:
        return False
    return True


def _server_package(name: str) -> Package:
    try:
        distribution = metadata.distribution(name)
    except metadata.PackageNotFoundError:
        return Package(name, "?", "UNKNOWN (not installed)", "")
    meta = distribution.metadata
    license_ = (meta.get("License-Expression") or "").strip()
    if not license_:
        classifiers = [
            value.split(" :: ")[-1]
            for value in meta.get_all("Classifier") or []
            if value.startswith("License :: OSI Approved ::")
        ]
        mapped = [CLASSIFIERS.get(value, value) for value in classifiers]
        license_ = " OR ".join(dict.fromkeys(mapped))
    if not license_:
        text = (meta.get("License") or "").strip().splitlines()
        license_ = text[0][:60] if text else "UNKNOWN"
    url = meta.get("Home-page") or ""
    for entry in meta.get_all("Project-URL") or []:
        label, _, value = entry.partition(",")
        if label.strip().lower() in ("source", "repository", "homepage", "source code") and value:
            url = value.strip()
            break
    files = tuple(
        Path(distribution.locate_file(file))
        for file in distribution.files or ()
        if LICENSE_FILES.match(Path(str(file)).name) or "licenses/" in str(file)
    )
    return Package(meta["Name"], distribution.version, license_, url, files)


# --- client -------------------------------------------------------------------------------------


def client_packages() -> list[Package]:
    pnpm = shutil.which("pnpm") or "pnpm"
    output = subprocess.run(  # noqa: S603 (fixed arguments)
        [pnpm, "--filter", "client", "licenses", "list", "--prod", "--json"],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        check=True,
    ).stdout
    found: dict[tuple[str, str], Package] = {}
    for license_, entries in json.loads(output).items():
        for entry in entries:
            for version, path in zip(entry["versions"], entry["paths"], strict=False):
                folder = Path(path)
                files = (
                    tuple(child for child in folder.iterdir() if LICENSE_FILES.match(child.name))
                    if folder.is_dir()
                    else ()
                )
                found[(entry["name"], version)] = Package(
                    entry["name"], version, license_, entry.get("homepage") or "", files
                )
    return sorted(found.values(), key=lambda p: (p.name.lower(), p.version))


# --- desktop app --------------------------------------------------------------------------------


def crates(data: dict) -> list[Package]:
    """The crates linked into the app, from one ``cargo metadata``: the normal dependencies of
    the root, without development and build dependencies."""
    packages = {package["id"]: package for package in data["packages"]}
    nodes = {node["id"]: node for node in data["resolve"]["nodes"]}
    root = data["resolve"]["root"]
    seen, stack = {root}, [root]
    while stack:
        for dependency in nodes[stack.pop()]["deps"]:
            normal = any(kind["kind"] is None for kind in dependency["dep_kinds"])
            if normal and dependency["pkg"] not in seen:
                seen.add(dependency["pkg"])
                stack.append(dependency["pkg"])
    return [_crate(packages[key]) for key in seen - {root}]


def _crate(package: dict) -> Package:
    # Old crates separate choices with a slash.
    license_ = re.sub(r"\s*/\s*", " OR ", package.get("license") or "")
    if not license_:
        license_ = "UNKNOWN (license file)" if package.get("license_file") else "UNKNOWN"
    folder = Path(package["manifest_path"]).parent
    files = (
        tuple(child for child in folder.iterdir() if LICENSE_FILES.match(child.name))
        if folder.is_dir()
        else ()
    )
    url = package.get("repository") or package.get("homepage") or ""
    return Package(package["name"], package["version"], license_, url, files)


def desktop_packages() -> list[Package] | None:
    """The crates of the desktop app, or ``None`` without Rust."""
    cargo = shutil.which("cargo")
    if cargo is None:
        return None
    found: dict[tuple[str, str], Package] = {}
    for target in CARGO_TARGETS:
        output = subprocess.run(  # noqa: S603 (fixed arguments)
            [
                cargo,
                "metadata",
                "--format-version=1",
                "--locked",
                f"--filter-platform={target}",
                f"--manifest-path={CARGO_MANIFEST}",
            ],
            cwd=ROOT,
            capture_output=True,
            encoding="utf-8",
            check=True,
        ).stdout
        for package in crates(json.loads(output)):
            found[(package.name, package.version)] = package
    return sorted(found.values(), key=lambda p: (p.name.lower(), p.version))


# --- Android app --------------------------------------------------------------------------------


def locked_modules(text: str) -> list[tuple[str, str, str]]:
    """Group, artifact and version of what Gradle locked for the release build."""
    found = []
    for line in text.splitlines():
        coordinate, _, configurations = line.strip().partition("=")
        if "releaseRuntimeClasspath" in configurations.split(",") and coordinate != "empty":
            group, artifact, version = coordinate.split(":")
            found.append((group, artifact, version))
    return found


def fetch_pom(group: str, artifact: str, version: str) -> str:
    """The POM of a module. ``OSError`` if the repositories cannot be asked."""
    path = f"{group.replace('.', '/')}/{artifact}/{version}/{artifact}-{version}.pom"
    cached = POMS / path
    if cached.is_file():
        return cached.read_text(encoding="utf-8")
    for repository in MAVEN:
        try:
            with urllib.request.urlopen(f"{repository}/{path}", timeout=30) as answer:  # noqa: S310
                text = answer.read().decode("utf-8")
        except urllib.error.HTTPError as error:
            if error.code == 404:
                continue
            raise
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_text(text, encoding="utf-8")
        return text
    raise OSError(f"no repository has {group}:{artifact}:{version}")


def maven_license(name: str, url: str) -> str:
    """The SPDX identifier of a license as a POM names it; a name that is not known here needs
    a review (``UNKNOWN``), one of a copyleft license stays as it is."""
    if COPYLEFT.search(name):
        return name
    text = f"{name} {url}".lower()
    if "apache" in text and re.search(r"2\.0|version 2|apache-2", text):
        return "Apache-2.0"
    if re.fullmatch(r"(the )?mit( license)?", name.strip().lower()):
        return "MIT"
    for clauses in ("3", "2"):
        if re.search(rf"bsd[- ]{clauses}|{clauses}-clause bsd", text):
            return f"BSD-{clauses}-Clause"
    print(f"unrecognised license name: {name} <{url}>", file=sys.stderr)
    return "UNKNOWN"


def maven_package(
    group: str, artifact: str, version: str, pom: Callable[[str, str, str], str]
) -> Package:
    """A module with what its POM, or the POM of a parent, says about license and source."""
    licenses: list[str] = []
    url = ""
    coordinate: tuple[str, str, str] | None = (group, artifact, version)
    for _depth in range(5):
        if coordinate is None or (licenses and url):
            break
        root = ElementTree.fromstring(pom(*coordinate))  # noqa: S314 (no external entities)
        for element in root.iter():
            element.tag = element.tag.rpartition("}")[2]
        url = url or (root.findtext("url") or root.findtext("scm/url") or "").strip()
        licenses = licenses or [
            maven_license(entry.findtext("name") or "", entry.findtext("url") or "")
            for entry in root.findall("licenses/license")
        ]
        parent = root.find("parent")
        coordinate = (
            None
            if parent is None
            else tuple(parent.findtext(tag) for tag in ("groupId", "artifactId", "version"))
        )
    # Several licenses are read as all of them: a POM does not say that there is a choice.
    license_ = " AND ".join(dict.fromkeys(licenses)) or "UNKNOWN"
    return Package(f"{group}:{artifact}", version, license_, url)


def capacitor_packages() -> list[Package]:
    """The production packages of the Capacitor project."""
    lock = json.loads(NPM_LOCK.read_text(encoding="utf-8"))
    found = []
    for path, entry in lock["packages"].items():
        if path and not entry.get("dev"):
            name = path.rpartition("node_modules/")[2]
            url = f"https://www.npmjs.com/package/{name}/v/{entry['version']}"
            found.append(Package(name, entry["version"], entry.get("license", "UNKNOWN"), url))
    return found


def android_packages() -> list[Package] | None:
    """What the Android app ships beyond the client, or ``None`` if it cannot be told."""
    if not GRADLE_LOCK.is_file():
        print(f"{GRADLE_LOCK.name} of the Android app is missing", file=sys.stderr)
        return None
    try:
        modules = [
            maven_package(*module, fetch_pom)
            for module in locked_modules(GRADLE_LOCK.read_text(encoding="utf-8"))
        ]
    except OSError as error:
        print(f"the licenses of the Android app cannot be read: {error}", file=sys.stderr)
        return None
    return sorted(capacitor_packages() + modules, key=lambda p: (p.name.lower(), p.version))


# --- the file -----------------------------------------------------------------------------------


def table(packages: list[Package]) -> str:
    lines = ["| Package | Version | License (SPDX) | Source |", "|---|---|---|---|"]
    for package in packages:
        url = f"<{package.url}>" if package.url else ""
        lines.append(f"| `{package.name}` | {package.version} | {package.license} | {url} |")
    return "\n".join(lines)


LICENSE_TEXTS = """\
The server image contains under `/app/licenses` Anthology's `LICENSE`, this file and the license
files of every package in sections 1 and 2 (collected by `generate.py --texts`). The tagger image
contains its own `LICENSE`.

Every package of the desktop app contains Anthology's `LICENSE` and one file of notices with the
license files of what it contains (`generate.py --desktop-notices`); a component without such a
file is named there.

The `.apk` contains Anthology's `LICENSE`, this file and the license texts of everything in it:
the packages of sections 2 and 4 and the Maven modules of the build (`generate.py
--android-notices`, run by Gradle). A module without a license file of its own gets the standard
text of its license (Apache-2.0) and its NOTICE if it has one; the build fails for a component
without any text, and `generate.py --check-apk` checks the built app. The app shows them in
Settings \u203a About Anthology, as the other apps and the web client show this file."""


def replace(text: str, section: str, body: str) -> str:
    start, end = f"<!-- generated:{section}:start -->", f"<!-- generated:{section}:end -->"
    pattern = re.compile(re.escape(start) + r".*?" + re.escape(end), re.S)
    if not pattern.search(text):
        raise SystemExit(f"markers of section {section} are missing in {FILE.name}")
    return pattern.sub(lambda _match: f"{start}\n{body}\n{end}", text)


def exceptions() -> dict[str, str]:
    data = tomllib.loads(EXCEPTIONS.read_text(encoding="utf-8")) if EXCEPTIONS.exists() else {}
    return {_normal(item["package"]): item["reason"] for item in data.get("exception", [])}


def acceptable(license_: str) -> bool:
    """Whether the license can be used without copyleft and is known. A choice (``OR``) needs one
    such alternative, a combination (``AND``) needs all of its parts to be."""
    tokens = re.findall(r"[()]|[^\s()]+", license_)
    try:
        result = _choice(tokens)
        if not tokens:
            return result
    except ValueError:
        pass
    # Not an SPDX expression (e.g. the name of a classifier): judged as a whole.
    return not (COPYLEFT.search(license_) or license_.upper().startswith("UNKNOWN"))


def _choice(tokens: list[str]) -> bool:
    results = [_combination(tokens)]
    while tokens[:1] == ["OR"]:
        del tokens[0]
        results.append(_combination(tokens))
    return any(results)


def _combination(tokens: list[str]) -> bool:
    results = [_license(tokens)]
    while tokens[:1] == ["AND"]:
        del tokens[0]
        results.append(_license(tokens))
    return all(results)


def _license(tokens: list[str]) -> bool:
    word = tokens.pop(0) if tokens else ""
    if word == "(":
        result = _choice(tokens)
        if not tokens or tokens.pop(0) != ")":
            raise ValueError("unbalanced")
        return result
    if word in ("", ")", "AND", "OR", "WITH"):
        raise ValueError("a license was expected")
    if tokens[:1] == ["WITH"]:
        del tokens[:2]
    return not (COPYLEFT.search(word) or word.upper() == "UNKNOWN")


def problems(packages: list[Package], allowed: dict[str, str]) -> list[str]:
    found = []
    for package in packages:
        if not acceptable(package.license) and _normal(package.name) not in allowed:
            found.append(f"{package.name} {package.version}: {package.license}")
    return found


def collect(packages: list[Package], target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    for package in packages:
        folder = target / f"{package.name.replace('/', '__')}-{package.version}"
        for file in package.files:
            if file.is_file():
                folder.mkdir(exist_ok=True)
                shutil.copyfile(file, folder / file.name)


def license_texts(package: Package) -> list[str]:
    """The texts of a package's license files; some keep them in a folder."""
    files = [
        file
        for entry in package.files
        for file in ([entry] if entry.is_file() else sorted(entry.rglob("*")))
        if file.is_file()
    ]
    texts = [file.read_text(encoding="utf-8", errors="replace") for file in sorted(files)]
    return [text.replace("\r\n", "\n").strip() for text in texts if text.strip()]


DESKTOP_HEADER = (
    "Third-party notices of the Anthology desktop app",
    "",
    "Anthology is under the MIT License (file LICENSE). The app contains the components",
    "below. Those under the Mozilla Public License 2.0 are used unchanged; their source is",
    "available at the address listed with them.",
)
ANDROID_HEADER = (
    "Third-party notices of the Anthology Android app",
    "",
    "Anthology is under the MIT License (file LICENSE). The app contains the components",
    "below, each under the license named with it. Parts under the Mozilla Public License 2.0",
    "are used unchanged; their source is available at the address their notice names.",
)


def notices(
    packages: list[Package], header: tuple[str, ...] = DESKTOP_HEADER
) -> tuple[str, list[str]]:
    """One readable file for ``packages``: every component with license and source, then each
    license text once, under the components that ship it. Also returns the components without
    a license file, which the file lists too."""
    components, missing = [], []
    texts: dict[str, list[str]] = {}
    for package in packages:
        name = f"{package.name} {package.version}"
        components.append(f"- {name}: {package.license}, {package.url}")
        found = license_texts(package)
        if not found:
            missing.append(name)
        for text in dict.fromkeys(found):
            texts.setdefault(text, []).append(name)
    parts = [
        *header,
        "",
        "== Components ==",
        "",
        *components,
        "",
        "== Components without a license file in their package ==",
        "",
        *([f"- {name}" for name in missing] or ["none"]),
        "",
        "== License texts ==",
    ]
    for text, names in texts.items():
        parts += ["", "-" * 80, f"Used by: {', '.join(names)}", "-" * 80, "", text]
    return "\n".join(parts) + "\n", missing


# --- what the Android app ships -----------------------------------------------------------------


def archive_files(archive: Path, target: Path) -> tuple[Path, ...]:
    """The license and notice files of a jar or aar, also of the jars within an aar."""
    found: list[Path] = []

    def read(data: zipfile.ZipFile) -> None:
        for entry in data.namelist():
            name = PurePosixPath(entry).name
            if entry.endswith(".jar"):
                with zipfile.ZipFile(BytesIO(data.read(entry))) as inner:
                    read(inner)
            elif LICENSE_FILES.match(name) and not name.endswith(".class"):
                file = target / f"{len(found):03}" / name
                file.parent.mkdir(parents=True)
                file.write_bytes(data.read(entry))
                found.append(file)

    with zipfile.ZipFile(archive) as data:
        read(data)
    return tuple(found)


def with_text(package: Package) -> Package | None:
    """The package with a license text: its own, the one kept for it, or the standard text of
    its license. ``None`` if there is none."""
    if any(file.is_dir() or LICENSE_TEXT.match(file.name) for file in package.files):
        return package if license_texts(package) else None
    kept = TEXTS / f"{package.name.replace('/', '__')}-{package.version}.txt"
    if not kept.is_file():
        if package.license not in STANDARD_TEXTS:
            return None
        kept = TEXTS / f"{package.license}.txt"
    return replace_fields(package, files=(kept, *package.files))


def listed(text: str, section: str) -> list[Package]:
    """The packages of a generated section of the license file."""
    start, end = f"<!-- generated:{section}:start -->", f"<!-- generated:{section}:end -->"
    body = text[text.index(start) : text.index(end)]
    rows = re.findall(r"^\| `([^`]+)` \| ([^|]+) \| ([^|]+) \| ([^|]*)\|$", body, re.M)
    return [
        Package(name, version.strip(), license_.strip(), url.strip().strip("<>"))
        for name, version, license_, url in rows
    ]


def android_components(artifacts: str, temporary: Path) -> list[Package]:
    """Everything the app contains, with the license files that came with it. Section 4 of the
    license file names it; an archive of the build that it does not name is an error."""
    listing = listed(FILE.read_text(encoding="utf-8"), "android")
    modules = {(p.name, p.version): p for p in listing if ":" in p.name}
    files: dict[tuple[str, str], tuple[Path, ...]] = {}
    for number, line in enumerate(filter(None, artifacts.splitlines())):
        coordinate, path = line.split("\t")
        group, artifact, version = coordinate.split(":")
        key = (f"{group}:{artifact}", version)
        if key not in modules:
            raise SystemExit(f"not in {FILE.name}, run tools/licenses/generate.py: {coordinate}")
        files[key] = files.get(key, ()) + archive_files(Path(path), temporary / str(number))
    found = {(p.name, p.version): p for p in client_packages()}
    for package in capacitor_packages():
        folder = CAPACITOR / "node_modules" / package.name
        own = tuple(f for f in folder.glob("*") if LICENSE_FILES.match(f.name))
        found[(package.name, package.version)] = replace_fields(package, files=own)
    for key, package in modules.items():
        found[key] = replace_fields(package, files=files.get(key, ()))
    return [found[key] for key in sorted(found, key=lambda k: (k[0].lower(), k[1]))]


def write_android_notices(target: Path, artifacts: Path) -> int:
    with tempfile.TemporaryDirectory() as temporary:
        components = android_components(artifacts.read_text(encoding="utf-8"), Path(temporary))
        complete = [with_text(package) for package in components]
        missing = [
            f"{package.name} {package.version} ({package.license})"
            for package, found in zip(components, complete, strict=True)
            if found is None
        ]
        if missing:
            for name in missing:
                print(f"no license text: {name}", file=sys.stderr)
            return 1
        text, _ = notices([package for package in complete if package], ANDROID_HEADER)
    target.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / "LICENSE", target / "LICENSE")
    shutil.copyfile(FILE, target / FILE.name)
    (target / "THIRD_PARTY_NOTICES.txt").write_text(text, encoding="utf-8")
    print(f"license texts of {len(components)} components in {target}")
    return 0


def apk_problems(apk: Path) -> list[str]:
    """What the built app lacks of the license texts."""
    with zipfile.ZipFile(apk) as data:
        names = set(data.namelist())
        absent = [f"{name} is missing" for name in APK_FILES if f"{APK_FOLDER}/{name}" not in names]
        if absent:
            return absent
        own, listing, notice = (
            data.read(f"{APK_FOLDER}/{name}").decode("utf-8") for name in APK_FILES
        )
    found = []
    if own != (ROOT / "LICENSE").read_text(encoding="utf-8"):
        found.append("LICENSE is not Anthology's")
    current = FILE.read_text(encoding="utf-8")
    if listing != current:
        found.append(f"{FILE.name} is not the current one")
    named = {
        name for line in re.findall(r"^Used by: (.*)$", notice, re.M) for name in line.split(", ")
    }
    for package in listed(current, "client") + listed(current, "android"):
        if f"{package.name} {package.version}" not in named:
            found.append(f"no license text of {package.name} {package.version}")
    return found


def write_desktop_notices(target: Path) -> int:
    crates_ = desktop_packages()
    if crates_ is None:
        print("cargo is needed for the notices of the desktop app", file=sys.stderr)
        return 1
    # Every component names where its source is, also without an address of its own.
    npm = "https://www.npmjs.com/package/{}/v/{}"
    cargo = "https://crates.io/crates/{}/{}"
    components = [
        replace_fields(package, url=package.url or page.format(package.name, package.version))
        for page, packages in ((npm, client_packages()), (cargo, crates_))
        for package in packages
    ]
    text, missing = notices(components)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    print(f"{len(components)} components in {target}")
    for name in missing:
        print(f"no license file: {name}", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="fail instead of writing")
    parser.add_argument("--texts", type=Path, help="copy the license files to this folder")
    parser.add_argument(
        "--server-texts",
        type=Path,
        help="only copy the server's license files to this folder (the image build)",
    )
    parser.add_argument(
        "--desktop-notices",
        type=Path,
        help="only write the license texts of the desktop app into this file (the package build)",
    )
    parser.add_argument(
        "--android-notices",
        type=Path,
        help="only write the license files of the Android app to this folder (its build)",
    )
    parser.add_argument("--artifacts", type=Path, help="the jars and aars of the Android build")
    parser.add_argument("--check-apk", type=Path, help="only check the license texts of an app")
    parser.add_argument(
        "--require-desktop", action="store_true", help="fail if Rust is not installed (CI)"
    )
    parser.add_argument(
        "--require-android",
        action="store_true",
        help="fail if the licenses of the Android app cannot be told (CI)",
    )
    options = parser.parse_args(argv)

    if options.server_texts:
        collect(server_packages(), options.server_texts)
        return 0
    if options.android_notices:
        return write_android_notices(options.android_notices, options.artifacts)
    if options.check_apk:
        found = apk_problems(options.check_apk)
        for line in found:
            print(f"{options.check_apk.name}: {line}", file=sys.stderr)
        return 1 if found else 0
    if options.desktop_notices:
        return write_desktop_notices(options.desktop_notices)
    server, client, desktop = server_packages(), client_packages(), desktop_packages()
    current = FILE.read_text(encoding="utf-8")
    wanted = replace(replace(current, "server", table(server)), "client", table(client))
    wanted = replace(wanted, "texts", LICENSE_TEXTS)
    if desktop is not None:
        wanted = replace(wanted, "desktop", table(desktop))
    elif options.require_desktop:
        print("cargo is needed to check the desktop app's licenses", file=sys.stderr)
        return 1
    else:
        print("Rust is not installed: section 3 (desktop app) is not checked", file=sys.stderr)
    android = android_packages()
    if android is not None:
        wanted = replace(wanted, "android", table(android))
    elif options.require_android:
        print("the licenses of the Android app have to be checked", file=sys.stderr)
        return 1
    else:
        print("section 4 (Android app) is not checked", file=sys.stderr)
    found = problems(server + client + (desktop or []) + (android or []), exceptions())
    if options.texts:
        collect(server + client, options.texts)
    if options.check:
        failed = False
        if wanted != current:
            print(f"{FILE.name} is out of date: run tools/licenses/generate.py", file=sys.stderr)
            failed = True
        for line in found:
            print(f"copyleft or unknown license without exception: {line}", file=sys.stderr)
            failed = True
        return 1 if failed else 0
    FILE.write_text(wanted, encoding="utf-8")
    for line in found:
        print(f"warning: copyleft or unknown license without exception: {line}", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
