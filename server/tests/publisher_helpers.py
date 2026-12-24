"""The fake publisher (``tools/fake-publisher``) on a local port, a fake clock and resolver for
tests of the publishers domain."""

import asyncio
import contextlib
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import uvicorn
from anthology_fake_publisher.app import Settings as FakeSettings
from anthology_fake_publisher.app import create_app as fake_app
from sqlalchemy.ext.asyncio import async_sessionmaker

from anthology.core.request_slots import Schedule
from anthology.publishers.client import Page, PublisherClient
from anthology.publishers.errors import Wait
from anthology.publishers.models import Publisher
from anthology.publishers.network import Network, PrivateHosts

HOST = "fake.test"


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 1, 1, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


class Resolver:
    """Names to addresses; every other name is 127.0.0.1. ``calls`` lists what was asked."""

    def __init__(self, **answers: list[str]) -> None:
        self.answers: dict[str, list[str]] = dict(answers)
        self.calls: list[str] = []

    async def __call__(self, host: str, port: int) -> list[str]:
        self.calls.append(host)
        return self.answers.get(host, ["127.0.0.1"])


@asynccontextmanager
async def serve(app, **config) -> AsyncIterator[int]:
    """``app`` on a free port of 127.0.0.1."""
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning", lifespan="off", **config)
    )
    task = asyncio.create_task(server.serve())
    try:
        async with asyncio.timeout(10):
            while not server.started:
                if task.done():
                    task.result()
                await asyncio.sleep(0.01)
        yield server.servers[0].sockets[0].getsockname()[1]
    finally:
        server.should_exit = True
        with contextlib.suppress(asyncio.CancelledError):
            await task


@asynccontextmanager
async def fake_publisher(**settings) -> AsyncIterator[tuple[str, object]]:
    """The fake site and its website URL (under the name ``fake.test``)."""
    app = fake_app(FakeSettings(**settings))
    async with serve(app) as port:
        yield f"http://{HOST}:{port}", app.state.site


async def add_publisher(sessionmaker: async_sessionmaker, website: str) -> uuid.UUID:
    async with sessionmaker() as session, session.begin():
        publisher = Publisher(
            name=website,
            sort_name=str(uuid.uuid4()),
            website=website,
            adapter_type="structured_data",
        )
        session.add(publisher)
    return publisher.id


class Rig:
    """What the clients of one server process share."""

    def __init__(
        self,
        sessionmaker: async_sessionmaker,
        clock: Clock,
        *,
        resolver: Resolver | None = None,
        private_hosts: str = f"{HOST},www.{HOST}",
        transport=None,
    ) -> None:
        self.sessionmaker = sessionmaker
        self.clock = clock
        self.resolver = resolver or Resolver()
        self.network = Network(
            PrivateHosts.parse(private_hosts), resolver=self.resolver, transport=transport
        )
        self.slots = Schedule(sessionmaker, clock)

    def client(
        self, publisher_id: uuid.UUID, website: str, *, rate: int = 60, **options
    ) -> PublisherClient:
        return PublisherClient(
            sessionmaker=self.sessionmaker,
            slots=self.slots,
            network=self.network,
            publisher_id=publisher_id,
            website=website,
            rate_limit_per_min=rate,
            clock=self.clock,
            **options,
        )

    async def get(self, client: PublisherClient, url: str) -> Page:
        """``client.get`` after waiting for the slots (on the fake clock)."""
        while True:
            try:
                return await client.get(url)
            except Wait as wait:
                self.clock.advance(wait.seconds)
