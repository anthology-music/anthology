"""The budget of a search in a catalogue of 100,000 products (spec: publishers, Searching a
catalogue; change publisher-catalogue-import 2.4)."""

import random
import time
import uuid

import pytest
from sqlalchemy import event, insert, text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from anthology.publishers import catalogue
from anthology.publishers.adapters.base import Hit, Query
from anthology.publishers.matching import identity
from anthology.publishers.models import CatalogueProduct, Publisher

pytestmark = [pytest.mark.performance, pytest.mark.usefixtures("clean_db")]

PRODUCTS = 100_000
SEARCHES = 100
WORDS = (
    "harbor lights march dance suite overture fantasy river mountain song winter summer "
    "night morning legend festival romance journey castle bridge forest ocean star city "
    "little golden silver ancient northern eastern hymn polka waltz intermezzo elegy"
).split()


def title(number: int) -> str:
    source = random.Random(number)  # noqa: S311  (generated data)
    return " ".join(source.sample(WORDS, source.randint(1, 4))).title()


@pytest.mark.scenario("publishers > Searching a catalogue > Large catalogue")
async def test_a_search_in_a_large_catalogue(engine: AsyncEngine) -> None:
    if engine.dialect.name != "postgresql":
        pytest.skip("performance budgets are measured on PostgreSQL")
    sessionmaker = async_sessionmaker(engine)
    publisher_id, generation = uuid.uuid4(), uuid.uuid4()
    async with sessionmaker() as session, session.begin():
        session.add(
            Publisher(
                id=publisher_id, name="Large", sort_name="large", adapter_type="catalogue_file"
            )
        )
    for start in range(0, PRODUCTS, 1_000):
        rows = []
        for number in range(start, start + 1_000):
            hit = Hit(title=title(number), arrangers=[f"Name Person{number % 500}"])
            hit.order_number = str(number)
            hit.key = identity(hit)
            rows.append(catalogue.product_row(publisher_id, generation, number, hit))
        async with sessionmaker() as session, session.begin():
            await session.execute(insert(CatalogueProduct), rows)
    async with engine.connect() as connection:
        await connection.execute(text("ANALYZE catalogue_products"))
        await connection.commit()

    took = []
    for number in range(0, PRODUCTS, PRODUCTS // SEARCHES):
        query = Query(title(number), f"Person{number % 500}")
        async with sessionmaker() as session, session.begin():
            started = time.perf_counter()
            hits = await catalogue.find(session, publisher_id, generation, query, 5)
            took.append(time.perf_counter() - started)
        assert hits
        assert catalogue.title_key(hits[0].title) == catalogue.title_key(query.title)

    took.sort()
    p95 = took[int(len(took) * 0.95) - 1]
    print(f"catalogue search: median {took[len(took) // 2]:.3f} s, p95 {p95:.3f} s")
    assert p95 < 0.2

    # The statement of the search uses the trigram index.
    statements = []

    def keep(conn, cursor, statement, parameters, context, executemany) -> None:
        statements.append((statement, parameters))

    event.listen(engine.sync_engine, "before_cursor_execute", keep)
    try:
        async with sessionmaker() as session, session.begin():
            await catalogue.find(session, publisher_id, generation, Query(title(0)), 5)
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", keep)
    statement, parameters = statements[-1]
    async with engine.connect() as connection:
        await connection.execute(text("SET LOCAL pg_trgm.similarity_threshold = 0.3"))
        found = await connection.exec_driver_sql(f"EXPLAIN {statement}", parameters)
        plan = "\n".join(line for (line,) in found)
    assert "ix_catalogue_products_title_trigram" in plan, plan
