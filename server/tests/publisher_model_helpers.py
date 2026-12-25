"""An installation with a fake language model and publishers of the ``language_model`` adapter
whose fake sites show plain pages of "Label: value" lines."""

import json
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from anthology_fake_language_model.app import Answer as ModelAnswer
from anthology_fake_language_model.app import Model
from anthology_fake_language_model.app import create_app as fake_model_app

from anthology.core.config import Settings
from anthology.publishers.models import Publisher
from anthology.search.normalize import fold
from tests.publisher_editions_helpers import Env, environment
from tests.publisher_helpers import serve


@asynccontextmanager
async def fake_model() -> AsyncIterator[tuple[str, Model]]:
    """The fake server's address (``host:port``) and its state."""
    app = fake_model_app()
    async with serve(app) as port:
        yield f"127.0.0.1:{port}", app.state.model


def model_settings(settings: Settings, host: str, **values) -> Settings:
    return settings.model_copy(
        update={"llm_api": "openai", "llm_model": "fake", "llm_url": f"http://{host}/v1"} | values
    )


def product_page(title: str | None, head: str = "", extra: str = "", **lines: str) -> str:
    """A page without structured data. ``lines``: label (``_`` for a space) -> value."""
    body = "".join(f"<p>{label.replace('_', ' ')}: {value}</p>" for label, value in lines.items())
    heading = f"<h1>{title}</h1>" if title else ""
    return (
        f"<!DOCTYPE html><html><head>{head}</head>"
        f"<body><main>{heading}{body}{extra}</main></body></html>"
    )


def results_page(*titles: tuple[str, str], head: str = "", link_class: str = "") -> str:
    """A list of (title, path) without structured data."""
    rows = "".join(
        f'<li><a class="{link_class}" href="{path}">{title}</a></li>' for title, path in titles
    )
    return (
        f"<!DOCTYPE html><html><head>{head}</head>"
        f"<body><main><h1>Results</h1><ul>{rows}</ul></main></body></html>"
    )


@dataclass
class ModelEnv:
    env: Env
    model: Model
    host: str

    async def publisher(
        self,
        name: str = "Plain Winds",
        *,
        host: str = "fake.test",
        confirmed: str | None = None,
        **config,
    ) -> Publisher:
        """An active publisher whose pages the model reads, confirmed for the model's host."""
        env = self.env
        website = env.fake.website.replace("fake.test", host)
        async with env.sessionmaker() as session, session.begin():
            publisher = Publisher(
                id=uuid.uuid4(),
                name=name,
                sort_name=fold(name),
                website=website,
                adapter_type="language_model",
                adapter_config_json=json.dumps(
                    {"search_url": f"{website}/find?q={{query}}"} | config
                ),
                rate_limit_per_min=60,
                active=True,
                terms_confirmed_at=env.clock(),
                confirmed_model_host=confirmed or self.host,
            )
            session.add(publisher)
        return publisher

    def shop(self, *products: tuple[str, dict], **results) -> None:
        """The search page lists these products (title, lines of the product page)."""
        env = self.env
        env.fake.answer(
            "/find",
            body=results_page(
                *((title, f"/item/{n}") for n, (title, _) in enumerate(products, 1)), **results
            ),
        )
        for number, (title, lines) in enumerate(products, 1):
            env.fake.answer(f"/item/{number}", body=product_page(title, **lines))

    async def search(self, work_id: uuid.UUID) -> dict[str, list[str]]:
        """A manual search with all its jobs: job ID -> messages of its items."""
        env = self.env
        await env.request("POST", f"/works/{work_id}/publisher-search", 202)
        rows = (await env.searches(work_id)).values()
        jobs = sorted({row.job_id for row in rows if row.job_id is not None}, key=str)
        found = {str(job_id): await env.run(job_id) for job_id in jobs}
        env.clock.advance(1)
        return found

    def answer(self, **values) -> None:
        self.model.answers.append(ModelAnswer(**values))


@asynccontextmanager
async def model_environment(
    settings: Settings, *, background: bool = False, **values
) -> AsyncIterator[ModelEnv]:
    async with (
        fake_model() as (host, model),
        environment(model_settings(settings, host, **values), background=background) as env,
    ):
        yield ModelEnv(env, model, host)
