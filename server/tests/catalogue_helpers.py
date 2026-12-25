"""Generated catalogue files and the way of an admin through import, test and activation, for
the tests of publishers with a catalogue file."""

import io
import json
import uuid
from collections.abc import Sequence

from openpyxl import Workbook
from sqlalchemy import func, select

from anthology.publishers.models import CatalogueProduct, Publisher
from tests.publisher_editions_helpers import API, Env

HEADINGS = ["Titel", "Komponist", "Arrangeur", "Bestellnummer", "Besetzung", "Grad", "Dauer"]


def row(
    title: str = "Harbor Lights",
    composer: str = "Ada Example",
    arranger: str = "Ben Sample",
    number: str = "EX-1",
    instrumentation: str = "Concert Band",
    grade: str = "3",
    duration: str = "4:30",
) -> list[str]:
    return [title, composer, arranger, number, instrumentation, grade, duration]


def csv_file(rows: Sequence[Sequence[str]], headings: Sequence[str] | None = HEADINGS) -> bytes:
    lines = ([list(headings)] if headings else []) + [list(cells) for cells in rows]
    return "".join(";".join(cells) + "\r\n" for cells in lines).encode()


def xlsx_file(*sheets: tuple[str, Sequence[Sequence[object]]]) -> bytes:
    book = Workbook()
    book.remove(book.active)
    for title, rows in sheets:
        sheet = book.create_sheet(title)
        for cells in rows:
            sheet.append(list(cells))
    stream = io.BytesIO()
    book.save(stream)
    return stream.getvalue()


class Band:
    """A publisher with a catalogue file, and what an admin does with it."""

    def __init__(self, env: Env, publisher_id: str) -> None:
        self.env = env
        self.id = publisher_id
        self.uuid = uuid.UUID(publisher_id)

    @classmethod
    async def create(cls, env: Env, name: str = "Band Archive", **values) -> "Band":
        response = await env.request(
            "POST",
            "/publishers",
            201,
            user=env.admin,
            name=name,
            adapter_type="catalogue_file",
            **values,
        )
        return cls(env, response.json()["id"])

    @property
    def path(self) -> str:
        return f"/publishers/{self.id}"

    async def upload(
        self, content: bytes, name: str = "list.csv", expect: int = 201, user=None
    ) -> dict:
        response = await self.env.client.post(
            f"{API}{self.path}/catalogue/files",
            params={"name": name},
            content=content,
            headers=(user or self.env.admin).headers,
        )
        assert response.status_code == expect, response.text
        return response.json()

    async def preview(self, upload: str, expect: int = 200, **params) -> dict:
        response = await self.env.client.get(
            f"{API}{self.path}/catalogue/files/{upload}",
            params=params,
            headers=self.env.admin.headers,
        )
        assert response.status_code == expect, response.text
        return response.json()

    async def start(self, upload: str, expect: int = 202, **values) -> dict:
        """Start the import with the suggested heading row and columns, or those given."""
        if "columns" not in values or "heading_row" not in values:
            suggested = await self.preview(upload)
            values.setdefault("columns", suggested["columns"])
            values.setdefault("heading_row", suggested["heading_row"])
        response = await self.env.request(
            "POST",
            f"{self.path}/catalogue/import",
            expect,
            user=self.env.admin,
            upload=upload,
            **values,
        )
        return response.json()

    async def state(self) -> dict:
        response = await self.env.request("GET", f"{self.path}/catalogue", 200, user=self.env.admin)
        return response.json()

    async def import_file(self, content: bytes, name: str = "list.csv", **values) -> list:
        upload = (await self.upload(content, name))["upload"]
        job = await self.start(upload, **values)
        return await self.env.run(job["job_id"])

    async def publisher(self) -> Publisher:
        async with self.env.sessionmaker() as session:
            return await session.get_one(Publisher, self.uuid)

    async def test_search(self, title: str = "Harbor Lights", person: str | None = None) -> dict:
        started = await self.env.request(
            "POST",
            f"{self.path}/test",
            202,
            user=self.env.admin,
            title=title,
            person=person,
        )
        await self.env.run(started.json()["job_id"])
        response = await self.env.request("GET", f"{self.path}/test", 200, user=self.env.admin)
        return response.json()

    async def activate(self, expect: int = 200) -> dict:
        response = await self.env.request(
            "POST", f"{self.path}/activate", expect, user=self.env.admin, terms_confirmed=False
        )
        return response.json()

    async def test_and_activate(self, title: str = "Harbor Lights") -> None:
        assert (await self.test_search(title))["state"] == "ok"
        await self.activate()

    async def search_catalogue(self) -> list[str] | None:
        """Run the running search of the whole catalogue, if there is one."""
        job_id = (await self.publisher()).catalogue_job_id
        if job_id is None or (await self.env.job(job_id)).status.value != "queued":
            return None
        return await self.env.run(job_id)

    async def products(self) -> list[dict]:
        """The stored products of every generation."""
        query = (
            select(CatalogueProduct.hit_json)
            .where(CatalogueProduct.publisher_id == self.uuid)
            .order_by(CatalogueProduct.position, CatalogueProduct.id)
        )
        async with self.env.sessionmaker() as session:
            return [json.loads(value) for value in await session.scalars(query)]

    async def product_count(self) -> int:
        async with self.env.sessionmaker() as session:
            return await session.scalar(
                select(func.count())
                .select_from(CatalogueProduct)
                .where(CatalogueProduct.publisher_id == self.uuid)
            )


async def active_band(env: Env, rows: Sequence[Sequence[str]], **values) -> Band:
    """An active band archive with these rows, its first search not yet run."""
    band = await Band.create(env, **values)
    assert await band.import_file(csv_file(rows)) == ["done"]
    await band.test_and_activate(rows[0][0])
    return band
