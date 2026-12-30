"""The third-party license tool (change first-release): copyleft and unknown licenses need an
exception, and the generated sections replace only their markers."""

import importlib.util
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parents[2] / "tools" / "licenses" / "generate.py"
spec = importlib.util.spec_from_file_location("license_tool", TOOL)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


def package(name: str, license_: str):
    return tool.Package(name, "1.0", license_, "")


@pytest.mark.parametrize(
    ("license_", "refused"),
    [
        ("MIT", False),
        ("Apache-2.0 OR BSD-3-Clause", False),
        ("MPL-2.0", False),
        ("GPL-3.0-only", True),
        ("LGPL-2.1-or-later", True),
        ("AGPL-3.0", True),
        ("GNU General Public License v2 (GPLv2)", True),
        ("UNKNOWN", True),
        # A choice needs one acceptable alternative, a combination all of its parts.
        ("MIT OR LGPL-2.1", False),
        ("MIT OR Apache-2.0 OR LGPL-2.1-or-later", False),
        ("(MIT OR GPL-2.0-only) AND Unicode-3.0", False),
        ("Apache-2.0 WITH LLVM-exception OR MIT", False),
        ("GPL-2.0-only OR LGPL-2.1-only", True),
        ("MIT AND GPL-3.0-only", True),
        ("(MIT OR Apache-2.0) AND LGPL-2.1", True),
        ("GPL-2.0-only WITH Classpath-exception-2.0", True),
        ("UNKNOWN (license file)", True),
    ],
)
def test_copyleft_and_unknown_licenses_are_refused(license_: str, refused: bool) -> None:
    assert bool(tool.problems([package("some-package", license_)], {})) is refused


def test_an_exception_allows_a_package() -> None:
    found = tool.problems(
        [package("Some_Package", "LGPL-3.0"), package("other", "GPL-2.0")],
        {"some-package": "dynamically loaded, reviewed"},
    )

    assert found == ["other 1.0: GPL-2.0"]


def test_only_the_marked_section_is_replaced() -> None:
    text = (
        "intro\n<!-- generated:server:start -->\nold\n<!-- generated:server:end -->\n"
        "<!-- generated:client:start -->\nkept\n<!-- generated:client:end -->\n"
    )

    replaced = tool.replace(text, "server", tool.table([package("fastapi", "MIT")]))

    assert "old" not in replaced and "kept" in replaced
    assert "| `fastapi` | 1.0 | MIT |  |" in replaced


def test_the_repository_file_is_current() -> None:
    """What CI's job "licenses" checks: the generated sections match the lockfiles."""
    if not (TOOL.parents[2] / "node_modules").is_dir():
        pytest.skip("the client's packages are not installed")
    assert tool.main(["--check"]) == 0


def test_crates_are_the_linked_ones_of_the_app(tmp_path: Path) -> None:
    def crate(name: str, license_: str | None) -> dict:
        manifest = str(tmp_path / name / "Cargo.toml")
        return {
            "id": name,
            "name": name,
            "version": "1.0",
            "license": license_,
            "manifest_path": manifest,
        }

    def node(name: str, **kinds: str | None) -> dict:
        deps = [{"pkg": pkg, "dep_kinds": [{"kind": kind}]} for pkg, kind in kinds.items()]
        return {"id": name, "deps": deps}

    data = {
        "packages": [
            crate("app", "MIT"),
            crate("linked", "MIT / Apache-2.0"),
            crate("below", None),
            crate("builder", "GPL-3.0"),
            crate("tester", "GPL-3.0"),
        ],
        "resolve": {
            "root": "app",
            "nodes": [
                node("app", linked=None, builder="build", tester="dev"),
                node("linked", below=None),
                node("below"),
                node("builder"),
                node("tester"),
            ],
        },
    }

    found = {package.name: package.license for package in tool.crates(data)}

    assert found == {"linked": "MIT OR Apache-2.0", "below": "UNKNOWN"}


def test_without_rust_the_other_sections_are_still_checked(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    file = tmp_path / "THIRD_PARTY_LICENSES.md"
    server, client = [package("fastapi", "MIT")], [package("vue", "MIT")]
    text = "".join(
        f"<!-- generated:{name}:start -->\n{body}\n<!-- generated:{name}:end -->\n"
        for name, body in (
            ("server", tool.table(server)),
            ("client", tool.table(client)),
            ("desktop", "kept"),
            ("android", "kept too"),
        )
    )
    file.write_text(text, encoding="utf-8")
    monkeypatch.setattr(tool, "FILE", file)
    monkeypatch.setattr(tool, "server_packages", lambda: server)
    monkeypatch.setattr(tool, "client_packages", lambda: client)
    monkeypatch.setattr(tool.shutil, "which", lambda _name: None)
    monkeypatch.setattr(tool, "android_packages", lambda: None)

    assert tool.main(["--check"]) == 0
    assert "not checked" in capsys.readouterr().err
    assert tool.main(["--check", "--require-desktop"]) == 1
    assert file.read_text(encoding="utf-8") == text
    # A change of the other sections is still noticed.
    monkeypatch.setattr(tool, "server_packages", lambda: [package("fastapi", "GPL-3.0")])
    assert tool.main(["--check"]) == 1


def test_the_notices_of_the_desktop_app_carry_every_text_once(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "LICENSE-MIT").write_bytes(b"Copyright A\r\nThe MIT text\r\n")
    (tmp_path / "b" / "LICENSES").mkdir(parents=True)
    (tmp_path / "b" / "LICENSES" / "mit.txt").write_text("Copyright A\nThe MIT text\n")
    (tmp_path / "b" / "NOTICE").write_text("Notice of B")
    packages = [
        tool.Package("a", "1.0", "MIT", "https://a.test", (tmp_path / "a" / "LICENSE-MIT",)),
        tool.Package(
            "b",
            "2.0",
            "MPL-2.0",
            "https://b.test",
            (tmp_path / "b" / "LICENSES", tmp_path / "b" / "NOTICE"),
        ),
        tool.Package("c", "3.0", "MIT", "https://c.test"),
    ]

    text, missing = tool.notices(packages)

    assert missing == ["c 3.0"]
    assert "- b 2.0: MPL-2.0, https://b.test" in text
    assert text.count("The MIT text") == 1 and "Used by: a 1.0, b 2.0" in text
    assert "Notice of B" in text
    assert "== Components without a license file in their package ==\n\n- c 3.0" in text


def test_the_notices_name_a_source_for_every_component(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(tool, "client_packages", lambda: [package("vue", "MIT")])
    monkeypatch.setattr(tool, "desktop_packages", lambda: [package("tauri", "MIT")])
    monkeypatch.setattr(tool, "server_packages", lambda: pytest.fail("not part of the app"))
    target = tmp_path / "notices" / "THIRD_PARTY_NOTICES.txt"

    assert tool.main(["--desktop-notices", str(target)]) == 0

    text = target.read_text(encoding="utf-8")
    assert "- vue 1.0: MIT, https://www.npmjs.com/package/vue/v/1.0" in text
    assert "- tauri 1.0: MIT, https://crates.io/crates/tauri/1.0" in text
    assert "no license file: tauri 1.0" in capsys.readouterr().err
    monkeypatch.setattr(tool, "desktop_packages", lambda: None)
    assert tool.main(["--desktop-notices", str(target)]) == 1


def pom(body: str) -> str:
    return f'<project xmlns="http://maven.apache.org/POM/4.0.0">{body}</project>'


def licenses(*names: str) -> str:
    entries = "".join(f"<license><name>{name}</name></license>" for name in names)
    return f"<licenses>{entries}</licenses>"


def test_the_android_app_ships_what_the_release_build_locked() -> None:
    lock = (
        "# This is a Gradle generated file\n"
        "androidx.media3:media3-session:1.11.2=releaseRuntimeClasspath\n"
        "org.example:both:2.0=releaseCompileClasspath,releaseRuntimeClasspath\n"
        "junit:junit:4.13.2=debugUnitTestRuntimeClasspath\n"
        "empty=releaseAnnotationProcessorClasspath\n"
    )

    assert tool.locked_modules(lock) == [
        ("androidx.media3", "media3-session", "1.11.2"),
        ("org.example", "both", "2.0"),
    ]


@pytest.mark.parametrize(
    ("names", "expected", "refused"),
    [
        (["The Apache Software License, Version 2.0"], "Apache-2.0", False),
        (["The MIT License"], "MIT", False),
        (["BSD 3-Clause"], "BSD-3-Clause", False),
        (["Android Software Development Kit License"], "UNKNOWN", True),
        (["Apache-2.0", "Android Software Development Kit License"], None, True),
        (["Apache-2.0", "GNU General Public License, version 2"], None, True),
        ([], "UNKNOWN", True),
    ],
)
def test_licenses_of_maven_modules(names: list[str], expected: str | None, refused: bool) -> None:
    found = tool.maven_package("g", "a", "1", lambda *_: pom(licenses(*names)))

    assert expected is None or found.license == expected
    assert bool(tool.problems([found], {})) is refused


def test_a_maven_module_takes_license_and_address_from_its_parent() -> None:
    parent = (
        "<parent><groupId>g</groupId><artifactId>parent</artifactId><version>3</version></parent>"
    )
    poms = {
        "child": pom(parent),
        "parent": pom(licenses("Apache 2.0") + "<scm><url>https://src.test</url></scm>"),
    }

    found = tool.maven_package("g", "child", "1", lambda _group, name, _version: poms[name])

    assert found == tool.Package("g:child", "1", "Apache-2.0", "https://src.test")


def test_the_android_section_needs_the_lock_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(tool, "GRADLE_LOCK", tmp_path / "gradle.lockfile")
    assert tool.android_packages() is None
    (tmp_path / "gradle.lockfile").write_text("g:a:1=releaseRuntimeClasspath\n")
    (tmp_path / "package-lock.json").write_text(
        '{"packages": {"": {}, "node_modules/@x/y": {"version": "1", "license": "MIT"},'
        ' "node_modules/built": {"version": "2", "dev": true}}}'
    )
    monkeypatch.setattr(tool, "NPM_LOCK", tmp_path / "package-lock.json")
    monkeypatch.setattr(tool, "fetch_pom", lambda *_: pom(licenses("Apache-2.0")))

    found = [(package.name, package.license) for package in tool.android_packages()]

    assert found == [("@x/y", "MIT"), ("g:a", "Apache-2.0")]


def test_the_android_section_is_left_without_its_repositories(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "gradle.lockfile").write_text("g:a:1=releaseRuntimeClasspath\n")
    monkeypatch.setattr(tool, "GRADLE_LOCK", tmp_path / "gradle.lockfile")

    def unreachable(*_):
        raise OSError("no network")

    monkeypatch.setattr(tool, "fetch_pom", unreachable)

    assert tool.android_packages() is None
    assert "no network" in capsys.readouterr().err
