"""An app with active publishers at fake sites, a fake clock and a driver that runs jobs as the
runner does, for the tests of searching works, editions and work assignments."""

import json
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

import httpx
from anthology_fake_publisher.app import Answer
from fastapi import FastAPI
from httpx import AsyncClient, Response
from sqlalchemy import select

from anthology.api.app import create_app
from anthology.core import language_model
from anthology.core.config import Settings
from anthology.jobs import service as jobs
from anthology.jobs.handlers import ItemResult
from anthology.jobs.models import Job, JobItem, JobStatus
from anthology.publishers import jobs as publisher_jobs
from anthology.publishers.models import (
    Publication,
    PublicationWork,
    Publisher,
    PublisherSearch,
)
from anthology.publishers.network import Network, PrivateHosts
from anthology.publishers.service import PublisherAccess
from anthology.review.models import ReviewItem
from anthology.search.normalize import fold
from anthology.works.models import Person, Work
from tests.import_helpers import client_for, context
from tests.publisher_helpers import Clock, Resolver, fake_publisher
from tests.users_helpers import Account, create_user, login, setup_admin

API = "/api/v1"
HOSTS = ("fake.test", "other.test", "third.test")


@dataclass
class Site:
    """A publisher's fake site under one host name."""

    website: str
    site: object

    @property
    def paths(self) -> list[str]:
        return [path for path in self.site.paths if path != "/robots.txt"]

    def answer(self, path: str, **values) -> None:
        self.site.answers[path] = Answer(**values)


@dataclass
class Env:
    app: FastAPI
    client: AsyncClient
    clock: Clock
    admin: Account
    editor: Account
    listener: Account
    fake: Site
    waits: list[float] = field(default_factory=list)

    @property
    def access(self) -> PublisherAccess:
        return self.app.state.publishers

    @property
    def sessionmaker(self):
        return self.app.state.sessionmaker

    async def fake_page(self, piece: int = 1) -> str:
        """A product page of the fake site, to change and answer with."""
        async with httpx.AsyncClient() as client:
            local = self.fake.website.replace("fake.test", "127.0.0.1")
            return (await client.get(f"{local}/products/{piece}")).text

    async def publisher(
        self, name: str = "Example Winds", *, host: str = "fake.test", site: Site | None = None
    ) -> Publisher:
        """An active publisher of the structured-data adapter at ``site``."""
        website = (site or self.fake).website.replace("fake.test", host)
        async with self.sessionmaker() as session, session.begin():
            publisher = Publisher(
                id=uuid.uuid4(),
                name=name,
                sort_name=fold(name),
                website=website,
                adapter_type="structured_data",
                adapter_config_json=json.dumps({"search_url": f"{website}/search?q={{query}}"}),
                rate_limit_per_min=60,
                active=True,
            )
            session.add(publisher)
        return publisher

    async def request(
        self, method: str, path: str, expect: int, *, user: Account | None = None, **body
    ) -> Response:
        response = await self.client.request(
            method, API + path, headers=(user or self.editor).headers, json=body or None
        )
        assert response.status_code == expect, response.text
        return response

    async def work(
        self,
        title: str = "Harbor Lights",
        type: str = "arrangement",
        composer: str | None = "Ada Example",
        arranger: str | None = None,
        **values,
    ) -> uuid.UUID:
        credits = [
            {"role": role, "name": name}
            for role, name in (("composer", composer), ("arranger", arranger))
            if name
        ]
        response = await self.request(
            "POST", "/works", 201, title=title, type=type, credits=credits, **values
        )
        return uuid.UUID(response.json()["id"])

    async def patch_work(self, work_id: uuid.UUID, **values) -> None:
        await self.request("PATCH", f"/works/{work_id}", 204, **values)

    # --- jobs ---------------------------------------------------------------------------------

    async def job(self, job_id: uuid.UUID | str) -> Job:
        async with self.sessionmaker() as session:
            return await session.get_one(Job, uuid.UUID(str(job_id)))

    async def items(self, job_id: uuid.UUID | str) -> list[JobItem]:
        async with self.sessionmaker() as session:
            query = select(JobItem).where(JobItem.job_id == uuid.UUID(str(job_id)))
            return list(await session.scalars(query.order_by(JobItem.position)))

    async def claim(self, job_id: uuid.UUID) -> None:
        runner = self.app.state.job_runner
        async with self.sessionmaker() as session, session.begin():
            job = await session.get_one(Job, job_id)
            job.lease_owner = runner.owner
            await jobs.set_status(session, job, JobStatus.RUNNING)

    async def step(self, job_id: uuid.UUID, position: int) -> ItemResult:
        """One run of one item."""
        job = await self.job(job_id)
        handler = self.app.state.job_handlers.get(job.type)
        return await handler.run_item(context(job.id, json.loads(job.params_json), position))

    async def run(self, job_id: uuid.UUID | str) -> list[str]:
        """Run every item until it no longer waits, on the fake clock; returns the items'
        messages."""
        job_id = uuid.UUID(str(job_id))
        runner = self.app.state.job_runner
        await self.claim(job_id)
        messages = []
        for item in await self.items(job_id):
            for _ in range(200):
                result = await self.step(job_id, item.position)
                if result.wait_seconds is None:
                    break
                self.waits.append(result.wait_seconds)
                self.clock.advance(result.wait_seconds)
            else:
                raise AssertionError("the item does not end")
            await runner._finish_item(job_id, item.id, result)
            messages.append(result.message)
        await runner._complete_job(job_id)
        return messages

    async def search(self, work_id: uuid.UUID) -> list[str]:
        """A whole manual search."""
        response = await self.request("POST", f"/works/{work_id}/publisher-search", 202)
        messages = await self.run(response.json()["job_id"])
        self.clock.advance(1)
        return messages

    async def daily(self) -> dict[uuid.UUID, list[str]]:
        """The daily search as the schedule starts it: publisher ID -> item messages."""
        scheduler = self.app.state.scheduler
        await scheduler.run_once()  # computes the next time
        self.clock.advance(24 * 3600)
        await scheduler.run_once()
        async with self.sessionmaker() as session:
            unfinished = await session.scalars(
                select(Job)
                .where(
                    Job.type == "publisher_catalogue",
                    Job.status.not_in([JobStatus.DONE, JobStatus.FAILED, JobStatus.CANCELLED]),
                )
                .order_by(Job.created_at)
            )
            found = list(unfinished)
        return {
            uuid.UUID(json.loads(job.params_json)["publisher_id"]): await self.run(job.id)
            for job in found
        }

    # --- what is stored -----------------------------------------------------------------------

    async def entries(self, work_id: uuid.UUID | None = None, status: str | None = "open") -> list:
        query = select(ReviewItem).order_by(ReviewItem.created_at, ReviewItem.id)
        if work_id is not None:
            query = query.where(ReviewItem.subject_id == str(work_id))
        if status is not None:
            query = query.where(ReviewItem.status == status)
        async with self.sessionmaker() as session:
            return list(await session.scalars(query))

    async def entry(self, work_id: uuid.UUID, title: str = "Harbor Lights"):
        """The open entry of the work for the product with this title."""
        [found] = [
            item
            for item in await self.entries(work_id)
            if json.loads(item.summary_json)["proposed"] == title
        ]
        return found

    async def decide(self, entry, decision: str = "accept") -> str:
        response = await self.request(
            "POST", "/review/decisions", 200, ids=[str(entry.id)], decision=decision
        )
        return response.json()["status"]

    async def get_work(self, work_id: uuid.UUID) -> Work:
        async with self.sessionmaker() as session:
            return await session.get_one(Work, work_id)

    async def credits(self, work_id: uuid.UUID) -> list[tuple[str, str]]:
        from anthology.works import service as works

        async with self.sessionmaker() as session:
            found = (await works.credits_of(session, [work_id])).get(work_id, [])
        return [(role.value, person.name) for role, person in found]

    async def persons(self, name: str) -> list[Person]:
        async with self.sessionmaker() as session:
            return list(await session.scalars(select(Person).where(Person.name == name)))

    async def publications(self) -> list[Publication]:
        async with self.sessionmaker() as session:
            return list(await session.scalars(select(Publication).order_by(Publication.title)))

    async def links(self, work_id: uuid.UUID) -> dict[str, str]:
        """Product title -> state of its link to the work."""
        query = (
            select(Publication.title, PublicationWork.state)
            .join(PublicationWork, PublicationWork.publication_id == Publication.id)
            .where(PublicationWork.work_id == work_id)
        )
        async with self.sessionmaker() as session:
            return {title: state.value for title, state in await session.execute(query)}

    async def searches(self, work_id: uuid.UUID) -> dict[uuid.UUID, PublisherSearch]:
        async with self.sessionmaker() as session:
            rows = await session.scalars(
                select(PublisherSearch).where(PublisherSearch.work_id == work_id)
            )
            return {row.publisher_id: row for row in rows}


@asynccontextmanager
async def environment(settings: Settings, *, background: bool = False) -> AsyncIterator[Env]:
    """An app whose publishers resolve the test hosts to 127.0.0.1. With ``background`` the
    jobs, the schedules and the change feed run, on the real clock."""
    app = create_app(
        settings.model_copy(update={"background_tasks": background, "jobs_interactive_slots": 1})
    )
    async with app.router.lifespan_context(app), fake_publisher() as (website, site):
        clock = Clock()
        access = PublisherAccess(
            app.state.sessionmaker,
            settings,
            app.state.publisher_adapters,
            **({} if background else {"clock": clock}),
            network=Network(PrivateHosts.parse(",".join(HOSTS)), resolver=Resolver()),
            language_model=language_model.create(
                settings,
                app.state.sessionmaker,
                **({} if background else {"clock": clock}),
            ),
        )
        app.state.publishers = access
        if not background:
            app.state.scheduler._clock = clock
        for handler in (
            publisher_jobs.PublisherTestHandler,
            publisher_jobs.PublisherSearchHandler,
            publisher_jobs.PublisherCatalogueHandler,
            publisher_jobs.PublisherFileSearchHandler,
            publisher_jobs.CatalogueImportHandler,
        ):
            app.state.job_handlers.get(handler.type).bind(access)
        async with client_for(app) as client:
            admin = await setup_admin(client)
            await create_user(client, admin, "lena", role="editor")
            await create_user(client, admin, "erik")
            yield Env(
                app,
                client,
                clock,
                admin,
                await login(client, "lena"),
                await login(client, "erik"),
                Site(website, site),
            )
        await access.network.aclose()
        if access.language_model is not None:
            await access.language_model.aclose()
