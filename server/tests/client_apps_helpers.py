"""A fake of the project's releases for the tests of the apps: generated stand-ins for the
packages, a list signed with a throwaway key, and GitHub's addresses with their redirect.
Tests never reach GitHub.

For the end-to-end tests the module is a server of its own, with the fake injected into the
application factory (any generated release, the version of the server itself):

    uv run uvicorn tests.client_apps_helpers:create_app --factory --port 8490
"""

import asyncio
import contextlib
import importlib.util
import json
import tempfile
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path

import httpx
from fastapi import FastAPI

from anthology import __version__
from anthology.api import app as app_module
from anthology.client_apps.service import ReleaseSource
from anthology.core.config import Settings, get_settings
from tests.release_signer import Key, signature

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).parent / "fixtures/client_apps"
ASSETS = "release-assets.githubusercontent.com"

spec = importlib.util.spec_from_file_location("release_tool", ROOT / "tools/release/release.py")
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


def name(package: str, version: str) -> str:
    return next(p for p in release.PACKAGES if p.id == package).file_name(version)


class FakeRelease:
    """The assets of the release ``v<version>``, served as GitHub serves them."""

    def __init__(self, version: str, key: Key | None = None, size: int = 100) -> None:
        self.version = version
        self.key = key or Key()
        self.files: dict[str, bytes] = {}
        for package in release.PACKAGES:
            file = package.file_name(version)
            text = f"stand-in for {package.id} {version}\n".encode()
            self.files[file] = (text * (size // len(text) + 1))[:size]
        self.sign()
        self.requests: list[httpx.Request] = []
        # Files the release lacks, and answers that replace the usual ones, by name.
        self.missing: set[str] = set()
        self.answers: dict[str, Callable[[httpx.Request], Awaitable[httpx.Response]]] = {}
        self.redirect_to = f"https://{ASSETS}"

    def sign(self, listed: dict | None = None, comment: str | None = None) -> None:
        """Write ``packages.json`` for the files (or the given content) and sign it."""
        if listed is None:
            with tempfile.TemporaryDirectory() as folder:
                signatures = {}
                for package in release.PACKAGES:
                    file = package.file_name(self.version)
                    (Path(folder) / file).write_bytes(self.files[file])
                    if "update" in package.purposes:
                        signatures[package.id] = self.signature(self.files[file])
                listed = release.package_list(self.version, Path(folder), signatures)
        content = json.dumps(listed).encode()
        self.files[release.PACKAGE_LIST] = content
        self.files[f"{release.PACKAGE_LIST}.sig"] = self.signature(content, comment).encode()

    def signature(self, content: bytes, comment: str | None = None) -> str:
        return signature(self.key.private, content, comment or f"version:{self.version}")

    @property
    def listed(self) -> dict:
        return json.loads(self.files[release.PACKAGE_LIST])

    def write(self, folder: Path) -> Path:
        """The release as an operator puts it into the folder for packages."""
        folder.mkdir(parents=True, exist_ok=True)
        for file, content in self.files.items():
            (folder / file).write_bytes(content)
        return folder

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        file = request.url.path.rsplit("/", 1)[-1]
        if request.url.host == "github.com":
            expected = f"/anthology-music/anthology/releases/download/v{self.version}/{file}"
            if request.url.path != expected or file in self.missing:
                return httpx.Response(404)
            return httpx.Response(
                302,
                headers={
                    "Location": f"{self.redirect_to}/{file}?se=1",
                    "Set-Cookie": "session=github; Domain=github.com; Path=/",
                },
            )
        if answer := self.answers.get(file):
            return await answer(request)
        return slow_stream(self.files[file], pieces=1, delay=0)

    def source(self) -> ReleaseSource:
        return ReleaseSource(public_key=self.key.public, transport=httpx.MockTransport(self))


@contextlib.asynccontextmanager
async def apps_app(
    settings: Settings,
    folder: Path,
    fake: FakeRelease,
    *,
    version: str | None = None,
    **updates,
) -> AsyncIterator[FastAPI]:
    """A release of ``version`` (by default the fake's) with data of its own in ``folder``;
    without background tasks the tests run the jobs themselves (``settle``)."""
    values = {
        "data_dir": folder / "data",
        "build_version": f"v{version or fake.version}",
        "background_tasks": False,
        **updates,
    }
    app = app_module.create_app(settings.model_copy(update=values))
    app.state.release_source = fake.source()
    async with app.router.lifespan_context(app):
        yield app


@contextlib.asynccontextmanager
async def client_for(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


async def settle(app: FastAPI) -> None:
    """Run every job that can run."""
    runner = app.state.job_runner
    async with asyncio.timeout(20):
        while await runner.run_once() or runner.running:  # noqa: ASYNC110  (no signal)
            await asyncio.sleep(0.01)


def slow_stream(content: bytes, pieces: int, delay: float) -> httpx.Response:
    async def body():
        step = max(1, len(content) // pieces)
        for start in range(0, len(content), step):
            await asyncio.sleep(delay)
            yield content[start : start + step]

    return httpx.Response(200, content=body())


def create_app(settings: Settings | None = None) -> FastAPI:
    """The server of this source tree as a release, fetching from a fake release."""
    settings = settings or get_settings()
    if not settings.release_version:
        settings = settings.model_copy(update={"build_version": f"v{__version__}"})
    fake = FakeRelease(settings.release_version, size=4 * 1024 * 1024)
    for file, content in fake.files.items():
        if not file.startswith(release.PACKAGE_LIST):
            # Slow enough that the progress can be seen.
            fake.answers[file] = _slowly(content)
    app = app_module.create_app(settings)
    app.state.release_source = fake.source()
    return app


def _slowly(content: bytes):
    async def answer(_request: httpx.Request) -> httpx.Response:
        return slow_stream(content, pieces=20, delay=0.1)

    return answer
