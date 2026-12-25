"""The imported products of a catalogue file and the search in them (spec: publishers,
Searching a catalogue; design of change publisher-catalogue-import, Searching).

The products are part of no stream and write no change entries; the import does.
"""

import dataclasses
import json
import math
import uuid

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from anthology.publishers import matching
from anthology.publishers.adapters.base import Hit, Query
from anthology.publishers.models import CatalogueProduct, PublisherCatalogue

# The lowest trigram similarity of two titles that is still looked at.
SIMILARITY = 0.3
# A title ratio of 0.9 implies lengths within these factors of each other.
SHORTER, LONGER = 0.81, 1.24
MAX_KEY = 500


def title_key(title: str) -> str:
    """The form ``matching.similar_titles`` compares."""
    return " ".join(sorted(matching.title_words(title)))[:MAX_KEY]


def last_names(hit: Hit) -> str:
    """The last names of a product's persons, separated and surrounded by spaces."""
    found = (matching.last_name(name) for name in [*hit.arrangers, *hit.composers])
    return f" {' '.join(dict.fromkeys(name for name in found if name))} "


def product_row(publisher_id: uuid.UUID, generation: uuid.UUID, position: int, hit: Hit) -> dict:
    values = dataclasses.asdict(hit)
    del values["complete"]
    return {
        "publisher_id": publisher_id,
        "generation": generation,
        "position": position,
        "title_key": title_key(hit.title),
        "product_key": hit.key,
        "last_names": last_names(hit),
        "hit_json": json.dumps(values, ensure_ascii=False),
    }


async def visible(
    session: AsyncSession, publisher_id: uuid.UUID
) -> tuple[uuid.UUID, object] | None:
    """The visible generation and when it was imported; None before the first import."""
    row = (
        await session.execute(
            select(PublisherCatalogue.generation, PublisherCatalogue.imported_at).where(
                PublisherCatalogue.publisher_id == publisher_id
            )
        )
    ).first()
    return None if row is None or row.generation is None else (row.generation, row.imported_at)


async def find(
    session: AsyncSession,
    publisher_id: uuid.UUID,
    generation: uuid.UUID,
    query: Query,
    limit: int,
) -> list[Hit]:
    """The products whose title agrees with the searched one up to small differences: equal
    titles first, then those that name the searched person, then by similarity."""
    key = title_key(query.title)
    if not key:
        return []
    title = CatalogueProduct.title_key
    similarity = func.similarity(title, key)
    conditions = [
        CatalogueProduct.publisher_id == publisher_id,
        CatalogueProduct.generation == generation,
        func.length(title).between(math.ceil(SHORTER * len(key)), int(LONGER * len(key))),
    ]
    if session.bind.dialect.name == "postgresql":
        # ``%`` uses the trigram index; its threshold holds for this transaction only.
        await session.execute(text(f"SET LOCAL pg_trgm.similarity_threshold = {SIMILARITY}"))
        conditions.append(title.op("%")(key))
    else:
        conditions.append(similarity >= SIMILARITY)
    order = [(title == key).desc()]
    if query.person and (words := query.person.split()):
        if last := matching.last_name(words[-1]):
            named = CatalogueProduct.last_names.contains(f" {last} ", autoescape=True)
            order.append(named.desc())
    order += [similarity.desc(), CatalogueProduct.position]
    found = await session.scalars(
        select(CatalogueProduct.hit_json).where(*conditions).order_by(*order).limit(limit)
    )
    return [Hit(**json.loads(value)) for value in found]
