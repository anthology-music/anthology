"""The job ``client_apps.fetch``: one package from the project's release into the cache
(spec: client-apps, Source of the packages).

The request names the version and nothing else: no cookies, nothing about the installation and
a generic ``User-Agent``. Redirects are followed only to GitHub's own hosts, checked at every
step. The list is verified before anything it names is fetched; the file is written to a
temporary name, verified and renamed, unless the job was cancelled meanwhile.
"""

import asyncio
import contextlib
import errno
import hashlib
import logging
import os
import shutil
import time
import uuid
from collections.abc import AsyncIterator
from http.cookiejar import CookieJar, DefaultCookiePolicy
from pathlib import Path

import httpx

from anthology.client_apps import packages
from anthology.client_apps.service import JOB_TYPE, AppPackages, part_name
from anthology.jobs import service as jobs
from anthology.jobs.handlers import ItemContext, ItemResult
from anthology.jobs.models import JobStatus

logger = logging.getLogger(__name__)

USER_AGENT = "anthology"
TIMEOUT = httpx.Timeout(60.0, connect=10.0)
MAX_REDIRECTS = 5
# Kept free on the volume beyond the package.
RESERVE = 64 * 1024 * 1024
WRITE_BYTES = 1024 * 1024
CHECK_SECONDS = 1.0

# Codes of a failed fetch, shown to users (with those of ``packages``).
UNREACHABLE = "unreachable"
NOT_AVAILABLE_YET = "not_available_yet"
REDIRECT_REFUSED = "redirect_refused"
TOO_LARGE = "too_large"
NO_SPACE = "no_space"
NOT_LISTED = "not_listed"
FAILED = "failed"


class FetchError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class _Cancelled(Exception):
    pass


def allowed_address(url: httpx.URL) -> bool:
    """GitHub over HTTPS, and the hosts its release downloads redirect to."""
    return (
        url.scheme == "https"
        and url.port in (None, 443)
        and not url.userinfo
        and (url.host == "github.com" or url.host.endswith(".githubusercontent.com"))
    )


@contextlib.asynccontextmanager
async def open_release(client: httpx.AsyncClient, url: str) -> AsyncIterator[httpx.Response]:
    """The answer for a file of a release, following GitHub's redirects only."""
    address = httpx.URL(url)
    for _ in range(MAX_REDIRECTS + 1):
        if not allowed_address(address):
            raise FetchError(REDIRECT_REFUSED)
        response = await client.send(client.build_request("GET", address), stream=True)
        try:
            if response.is_redirect and "location" in response.headers:
                address = address.join(response.headers["location"])
                continue
            if response.status_code == 404:
                raise FetchError(NOT_AVAILABLE_YET)
            if response.status_code != 200:
                raise FetchError(UNREACHABLE)
            yield response
            return
        finally:
            await response.aclose()
    raise FetchError(REDIRECT_REFUSED)


class FetchPackageHandler:
    type = JOB_TYPE
    parallel_items = 1

    def __init__(self) -> None:
        self._apps: AppPackages | None = None

    def bind(self, apps: AppPackages) -> None:
        self._apps = apps

    async def run_item(self, ctx: ItemContext) -> ItemResult:
        apps = self._apps
        if apps is None:
            raise RuntimeError("client_apps handler is not bound")
        package = ctx.params["package"]
        # A job of the version before an update of the server ends without fetching.
        if ctx.params["version"] != apps.version or apps.reason or not apps.downloads:
            return ItemResult()
        try:
            await self._fetch(apps, ctx, package)
        except _Cancelled:
            return ItemResult()
        except (FetchError, packages.ListError) as error:
            return await self._failed(apps, ctx, package, error.code)
        except httpx.HTTPError as error:
            logger.info("fetching %s failed: %s", package, type(error).__name__)
            return await self._failed(apps, ctx, package, UNREACHABLE)
        except OSError as error:
            logger.warning("fetching %s failed", package, exc_info=True)
            code = NO_SPACE if error.errno == errno.ENOSPC else FAILED
            return await self._failed(apps, ctx, package, code)
        except Exception:
            logger.exception("fetching %s failed", package)
            return await self._failed(apps, ctx, package, FAILED)
        await apps.record(package, ctx.job_id, None)
        try:
            await apps.cleanup()
        except OSError:
            logger.warning("cleaning up the app packages failed", exc_info=True)
        return ItemResult()

    async def _failed(
        self, apps: AppPackages, ctx: ItemContext, package: str, code: str
    ) -> ItemResult:
        await apps.record(package, ctx.job_id, code)
        return ItemResult(failed=True, message=code)

    async def _fetch(self, apps: AppPackages, ctx: ItemContext, package: str) -> None:
        folder = apps.cache_folder
        base = f"{apps.source.download_url}/v{apps.version}"
        async with httpx.AsyncClient(
            transport=apps.source.transport,
            timeout=TIMEOUT,
            follow_redirects=False,
            # Nothing is stored and nothing is sent back.
            cookies=CookieJar(DefaultCookiePolicy(allowed_domains=[])),
            headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"},
        ) as client:
            content = await self._small(client, f"{base}/{packages.LIST_NAME}", packages.LIST_LIMIT)
            signature = await self._small(
                client, f"{base}/{packages.SIGNATURE_NAME}", packages.SIGNATURE_LIMIT
            )
            listed = await asyncio.to_thread(
                packages.read_list, content, signature, apps.source.public_key, apps.version
            )
            entry = listed.packages.get(package)
            if entry is None:
                raise FetchError(NOT_LISTED)
            await asyncio.to_thread(folder.mkdir, parents=True, exist_ok=True)
            for name, data in ((packages.SIGNATURE_NAME, signature), (packages.LIST_NAME, content)):
                await asyncio.to_thread(_replace_content, folder, ctx.job_id, name, data)
            # Already there (by another job or before): nothing to fetch.
            offer, _problem = await apps.find(package)
            if offer is not None:
                return
            free = (await asyncio.to_thread(shutil.disk_usage, folder)).free
            if free < entry.size + RESERVE:
                raise FetchError(NO_SPACE)
            await self._package(apps, ctx, client, f"{base}/{entry.name}", entry)

    async def _small(self, client: httpx.AsyncClient, url: str, limit: int) -> bytes:
        data = bytearray()
        async with open_release(client, url) as response:
            async for chunk in response.aiter_raw():
                data += chunk
                if len(data) > limit:
                    raise FetchError(TOO_LARGE)
        return bytes(data)

    async def _package(
        self,
        apps: AppPackages,
        ctx: ItemContext,
        client: httpx.AsyncClient,
        url: str,
        entry: packages.Entry,
    ) -> None:
        target = apps.cache_folder / entry.name
        temporary = apps.cache_folder / part_name(ctx.job_id)
        digest = hashlib.sha256()
        received, checked = 0, time.monotonic()
        file = await asyncio.to_thread(temporary.open, "xb")
        try:
            buffer = bytearray()
            async with open_release(client, url) as response:
                async for chunk in response.aiter_raw():
                    received += len(chunk)
                    if received > entry.size:
                        raise FetchError(TOO_LARGE)
                    buffer += chunk
                    if len(buffer) >= WRITE_BYTES:
                        await asyncio.to_thread(_write, file, digest, bytes(buffer))
                        buffer.clear()
                        await ctx.report(received / entry.size)
                    # Also on a slow connection, which fills the buffer rarely.
                    if time.monotonic() - checked >= CHECK_SECONDS:
                        checked = time.monotonic()
                        if await ctx.cancelled():
                            raise _Cancelled
            await asyncio.to_thread(_write, file, digest, bytes(buffer))
            await asyncio.to_thread(_sync, file)
            if received != entry.size or digest.hexdigest() != entry.sha256:
                raise FetchError(packages.CHECK_FAILED)
            if await ctx.cancelled():
                raise _Cancelled
            # A cancellation either sees the file or prevents it.
            async with apps.sessionmaker() as session, session.begin():
                job = await jobs.lock_job(session, ctx.job_id)
                if job is None or job.status != JobStatus.RUNNING:
                    raise _Cancelled
                await asyncio.to_thread(os.replace, temporary, target)
        finally:
            await asyncio.to_thread(file.close)
            await asyncio.to_thread(temporary.unlink, missing_ok=True)


def _write(file, digest, data: bytes) -> None:
    file.write(data)
    digest.update(data)


def _sync(file) -> None:
    file.flush()
    os.fsync(file.fileno())


def _replace_content(folder: Path, job_id: uuid.UUID, name: str, data: bytes) -> None:
    """Write a small file atomically; an equal one stays as it is."""
    target = folder / name
    try:
        if target.read_bytes() == data:
            return
    except FileNotFoundError:
        pass
    temporary = folder / part_name(job_id)
    try:
        temporary.write_bytes(data)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
