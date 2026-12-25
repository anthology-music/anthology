"""Publications and which works they are editions of (spec: publishers, Editions of works).

A publication is one product of a publisher, recognised again by its link, else its order
number; a product of a catalogue file by what its row holds (``Hit.key``). A link to a work is
``linked`` (the publication is an edition of it), or remembers that a person unlinked or
rejected it. Every change that an edition shows is recorded as ``work_edition``; changes that
the search finds by also as a change of the work.
"""

import hashlib
import json
import uuid
from collections.abc import Callable, Iterable
from datetime import datetime

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from anthology.core.changes import (
    ChangeOperation,
    ChangeScope,
    record_audit,
    record_change,
    record_changes,
)
from anthology.publishers.adapters.base import Hit
from anthology.publishers.matching import WorkFacts, compared, title_hash
from anthology.publishers.models import (
    CatalogueProduct,
    LinkOrigin,
    LinkState,
    Publication,
    PublicationWork,
    Publisher,
    PublisherCatalogue,
    PublisherSearch,
)
from anthology.publishers.network import on_website, parse_url
from anthology.publishers.values import origin_of
from anthology.review import service as review
from anthology.review.models import ReviewType
from anthology.works import service as works
from anthology.works.models import CreditRole, Work

# Change entries of editions (stream publishers.editions), named by the publication.
EDITION = "work_edition"
# The subject type of work assignments in the review list.
SUBJECT = "work"
TYPE = ReviewType.WORK_ASSIGNMENT


class EditionError(Exception):
    """``code``: ``not_found``."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def product_key(hit: Hit) -> str | None:
    """What a product is recognised by; None if the hit cannot be recognised again."""
    if hit.key:
        return hit.key
    for kind, value in (("link", hit.link), ("order", hit.order_number), ("ismn", hit.ismn)):
        if value:
            return hashlib.sha256(f"{kind}:{value}".encode()).hexdigest()
    return None


def suppression(work_id: uuid.UUID, publisher_id: uuid.UUID, key: str) -> str:
    """Of the review entry of one product and work: a rejection holds for these only."""
    return f"work:{work_id}|publisher:{publisher_id}|product:{key}"


async def _editions_changed(
    session: AsyncSession,
    publication_ids: Iterable[uuid.UUID],
    operation: ChangeOperation = ChangeOperation.UPDATE,
) -> None:
    await record_changes(
        session,
        entity_type=EDITION,
        entity_ids=list(publication_ids),
        operation=operation,
        scope=ChangeScope.SHARED,
    )


async def _works_of(session: AsyncSession, *conditions) -> list[uuid.UUID]:
    """The works that have an edition matching ``conditions``."""
    return list(
        await session.scalars(
            select(PublicationWork.work_id)
            .join(Publication, Publication.id == PublicationWork.publication_id)
            .where(PublicationWork.state == LinkState.LINKED, *conditions)
            .distinct()
        )
    )


# --- publications ---------------------------------------------------------------------------


def _same_persons(publication: Publication, hit: Hit) -> bool:
    composer = compared(hit.composers[0]) if hit.composers else ""
    arrangers = json.loads(publication.arrangers_json)
    return compared(publication.composer) == composer and sorted(
        map(compared, arrangers)
    ) == sorted(map(compared, hit.arrangers))


def _same_product(publication: Publication, hit: Hit) -> bool:
    """With the same title: an equal order number, or one missing on a side while the persons
    are equal."""
    theirs, ours = compared(publication.order_number), compared(hit.order_number)
    if theirs and ours:
        return theirs == ours
    return _same_persons(publication, hit)


async def _find_of_file(
    session: AsyncSession, publisher: Publisher, hit: Hit, key: str
) -> Publication | None:
    """A product of a catalogue file (``Hit.key``): by the key; else by the title among those
    whose row is not in the file any more, if exactly one fits (a corrected name, a column
    assigned later, a publisher that changed from its website to a file); else by the key
    among those of a deleted publisher with the same name."""
    own = Publication.publisher_id == publisher.id
    found = await session.scalar(select(Publication).where(own, Publication.product_key == key))
    if found is not None:
        return found
    in_file = (
        select(CatalogueProduct.id)
        .join(
            PublisherCatalogue,
            (PublisherCatalogue.publisher_id == CatalogueProduct.publisher_id)
            & (PublisherCatalogue.generation == CatalogueProduct.generation),
        )
        .where(
            CatalogueProduct.publisher_id == publisher.id,
            CatalogueProduct.product_key == Publication.product_key,
        )
        .exists()
    )
    same_title = await session.scalars(
        select(Publication)
        .where(own, Publication.title_hash == title_hash(hit.title), ~in_file)
        .order_by(Publication.id)
    )
    fitting = [publication for publication in same_title if _same_product(publication, hit)]
    if len(fitting) == 1:
        return fitting[0]
    kept = await session.scalars(
        select(Publication)
        .where(Publication.publisher_id.is_(None), Publication.product_key == key)
        .order_by(Publication.fetched_at.desc(), Publication.id)
    )
    name = compared(publisher.name)
    return next((p for p in kept if compared(p.publisher_name) == name), None)


async def _find(
    session: AsyncSession,
    publisher: Publisher,
    hit: Hit,
    key: str,
    *,
    by_order_number: bool = True,
) -> Publication | None:
    """By link (the key), then by order number, then among the publications of a deleted
    publisher with the same link."""
    own = Publication.publisher_id == publisher.id
    found = await session.scalar(select(Publication).where(own, Publication.product_key == key))
    if found is None and hit.order_number and by_order_number:
        found = await session.scalar(
            select(Publication)
            .where(own, Publication.order_number == hit.order_number)
            .order_by(Publication.fetched_at, Publication.id)
            .limit(1)
        )
    if found is None and hit.link:
        found = await session.scalar(
            select(Publication)
            .where(Publication.publisher_id.is_(None), Publication.product_key == key)
            .order_by(Publication.fetched_at.desc(), Publication.id)
            .limit(1)
        )
    return found


def _persons_and_title(publication: Publication, hit: Hit) -> bool:
    return compared(publication.title) == compared(hit.title) and sorted(
        map(compared, json.loads(publication.arrangers_json))
    ) == sorted(map(compared, hit.arrangers))


async def known_elsewhere(
    session: AsyncSession, publisher: Publisher, work_id: uuid.UUID, hit: Hit
) -> bool:
    """Whether a product a language model read is one the work already has a decision about,
    from this publisher and under another address: an equal order number; where one lacks a
    number, an equal title and equal arrangers and no other instrumentation. Two different
    numbers are two products."""
    key = product_key(hit)
    own = Publication.publisher_id == publisher.id
    if await session.scalar(select(Publication.id).where(own, Publication.product_key == key)):
        return False
    decided = await session.scalars(
        select(Publication)
        .join(PublicationWork, PublicationWork.publication_id == Publication.id)
        .where(own, PublicationWork.work_id == work_id)
    )
    number = compared(hit.order_number)
    instrumentation = compared(hit.instrumentation)
    for publication in decided:
        theirs = compared(publication.order_number)
        if number and theirs:
            if number == theirs:
                return True
            continue
        other = compared(publication.instrumentation)
        if _persons_and_title(publication, hit) and (
            not instrumentation or not other or instrumentation == other
        ):
            return True
    return False


async def _is_linked(session: AsyncSession, publication_id: uuid.UUID) -> bool:
    return bool(await _works_of(session, Publication.id == publication_id))


async def store(
    session: AsyncSession, publisher: Publisher, hit: Hit, fetched_at: datetime
) -> tuple[Publication, str | None] | None:
    """Store or update the publication of a matching hit; only values the page gives are
    written, of a row of a catalogue file all of them. Returns it with the key it had before
    if that changed, or None for a hit that cannot be recognised again. The caller holds the
    lock of the publisher.

    What a language model read is recognised by its address only, and changes only a
    publication that a model read and that is linked to no work. What no model read replaces
    what one did."""
    key = product_key(hit)
    if key is None or not hit.title:
        return None
    values = {
        "title": hit.title,
        "composer": hit.composers[0] if hit.composers else None,
        "arrangers_json": json.dumps(hit.arrangers) if hit.arrangers else None,
        "original_title": hit.original_title,
        "instrumentation": hit.instrumentation,
        "grade": hit.grade,
        "duration_sec": hit.duration_sec,
        "order_number": hit.order_number,
        "ismn": hit.ismn,
        "iswc": hit.iswc,
        "link": hit.link,
    }
    if hit.key:
        # A value removed from the file disappears from the edition.
        values["arrangers_json"] = values["arrangers_json"] or "[]"
        publication = await _find_of_file(session, publisher, hit, key)
    elif hit.from_model:
        values = {name: value for name, value in values.items() if value not in (None, "")}
        publication = await _find(session, publisher, hit, key, by_order_number=False)
    else:
        publication = await _find(session, publisher, hit, key)
        if (
            publication is not None
            and publication.from_model
            and not await _is_linked(session, publication.id)
        ):
            # Nothing of the model stays: what the page does not give is emptied.
            values["arrangers_json"] = values["arrangers_json"] or "[]"
        else:
            values = {name: value for name, value in values.items() if value not in (None, "")}
            if publication is not None and publication.from_model:
                values.setdefault("ismn", None)
    values["title_hash"] = title_hash(hit.title)
    if publication is None:
        publication = Publication(
            id=uuid.uuid4(),
            publisher_id=publisher.id,
            publisher_name=publisher.name,
            product_key=key,
            fetched_at=fetched_at,
            from_model=hit.from_model,
            **{"arrangers_json": "[]", **values},
        )
        session.add(publication)
        await session.flush()
        return publication, None
    if hit.from_model and (not publication.from_model or await _is_linked(session, publication.id)):
        # Its values stay; an edition of a deleted publisher gets its publisher back.
        if publication.publisher_id is None:
            publication.publisher_id = publisher.id
            publication.publisher_name = publisher.name
            await session.flush()
            if works_of := await _works_of(session, Publication.id == publication.id):
                await _editions_changed(session, [publication.id])
                await works.touched(session, works_of)
        return publication, None
    previous = None
    # A new link is the new key; without a link the key of the publication stays. A row of a
    # catalogue file always gives the new key.
    if (hit.key or hit.link) and publication.product_key != key:
        previous, publication.product_key = publication.product_key, key
    publication.from_model = hit.from_model
    renamed = publication.publisher_name != publisher.name
    publication.publisher_id = publisher.id
    publication.publisher_name = publisher.name
    for name, value in values.items():
        setattr(publication, name, value)
    publication.fetched_at = fetched_at
    await session.flush()
    works_of = await _works_of(session, Publication.id == publication.id)
    if works_of:
        await _editions_changed(session, [publication.id])
        if renamed:
            await works.touched(session, works_of)
    return publication, previous


async def facts(session: AsyncSession, work: Work) -> WorkFacts:
    """What ``work`` is matched by."""
    credits = (await works.credits_of(session, [work.id])).get(work.id, [])
    ismns = await session.scalars(
        select(Publication.ismn)
        .join(PublicationWork, PublicationWork.publication_id == Publication.id)
        .where(
            PublicationWork.work_id == work.id,
            PublicationWork.state == LinkState.LINKED,
            Publication.ismn.is_not(None),
            # What a language model read confirms nothing.
            Publication.from_model.is_(False),
        )
    )
    return WorkFacts(
        type=work.type,
        title=work.title,
        composers=[person.name for role, person in credits if role == CreditRole.COMPOSER],
        arrangers=[person.name for role, person in credits if role == CreditRole.ARRANGER],
        iswc=work.iswc,
        ismns=frozenset(ismns),
    )


# --- links ------------------------------------------------------------------------------------


async def link_of(
    session: AsyncSession, publication_id: uuid.UUID, work_id: uuid.UUID
) -> PublicationWork | None:
    return await session.get(PublicationWork, (publication_id, work_id), populate_existing=True)


async def add_link(
    session: AsyncSession,
    publication_id: uuid.UUID,
    work_id: uuid.UUID,
    origin: LinkOrigin,
    *,
    user_id: uuid.UUID | None,
    state: LinkState = LinkState.LINKED,
) -> bool:
    """Link, or remember a rejection; an existing state wins. Returns whether it was new."""
    if await link_of(session, publication_id, work_id) is not None:
        return False
    session.add(
        PublicationWork(publication_id=publication_id, work_id=work_id, state=state, origin=origin)
    )
    await session.flush()
    if state == LinkState.LINKED:
        await _linked_changed(session, publication_id, work_id, "edition_link", user_id)
    return True


async def _linked_changed(
    session: AsyncSession,
    publication_id: uuid.UUID,
    work_id: uuid.UUID,
    action: str,
    user_id: uuid.UUID | None,
) -> None:
    await record_audit(
        session,
        entity_type=SUBJECT,
        entity_id=work_id,
        action=action,
        user_id=user_id,
        diff={"publication": str(publication_id)},
    )
    await record_change(
        session,
        entity_type=EDITION,
        entity_id=publication_id,
        operation=ChangeOperation.UPDATE,
        scope=ChangeScope.SHARED,
    )
    await works.touched(session, [work_id])


async def _lock_work(session: AsyncSession, work_id: uuid.UUID) -> Work | None:
    """The review entries of the work, then the work (design: Lock order)."""
    await review.lock_subject(session, SUBJECT, work_id)
    return await works.lock_work(session, work_id)


async def unlink(
    session: AsyncSession, work_id: uuid.UUID, publication_id: uuid.UUID, *, user_id: uuid.UUID
) -> None:
    """The publication is no edition of the work any more, and no search links or suggests it
    again. Open additions suggested for it are closed."""
    if await _lock_work(session, work_id) is None:
        raise EditionError("not_found")
    link = await link_of(session, publication_id, work_id)
    if link is None or link.state == LinkState.REJECTED:
        raise EditionError("not_found")
    if link.state == LinkState.UNLINKED:
        return
    link.state = LinkState.UNLINKED
    await session.flush()
    publication = await session.get_one(Publication, publication_id, populate_existing=True)
    if publication.publisher_id is not None:
        await review.close_suggestion(
            session,
            TYPE,
            suppression(work_id, publication.publisher_id, publication.product_key),
            "source_changed",
        )
    await _linked_changed(session, publication_id, work_id, "edition_unlink", user_id)


async def restore(
    session: AsyncSession, work_id: uuid.UUID, publication_id: uuid.UUID, *, user_id: uuid.UUID
) -> None:
    """Undo an unlink."""
    if await _lock_work(session, work_id) is None:
        raise EditionError("not_found")
    link = await link_of(session, publication_id, work_id)
    if link is None or link.state == LinkState.REJECTED:
        raise EditionError("not_found")
    if link.state == LinkState.LINKED:
        return
    link.state = LinkState.LINKED
    await session.flush()
    await _linked_changed(session, publication_id, work_id, "edition_link", user_id)


# --- the publisher and the work ---------------------------------------------------------------


async def renamed(session: AsyncSession, publisher: Publisher) -> None:
    """Write the new name to the publications."""
    own = Publication.publisher_id == publisher.id
    ids = list(await session.scalars(select(Publication.id).where(own)))
    if not ids:
        return
    await session.execute(update(Publication).where(own).values(publisher_name=publisher.name))
    await _editions_changed(session, ids)
    await works.touched(session, await _works_of(session, own))


async def drop_foreign_links(
    session: AsyncSession, publisher_id: uuid.UUID, leads_to_website
) -> None:
    """Remove the product links that do not lead to the website any more (spec: publishers,
    Catalogue file); ``leads_to_website``: whether a link does."""
    after = None
    while True:
        query = (
            select(Publication.id, Publication.link)
            .where(Publication.publisher_id == publisher_id, Publication.link.is_not(None))
            .order_by(Publication.id)
            .limit(500)
        )
        if after is not None:
            query = query.where(Publication.id > after)
        batch = (await session.execute(query)).all()
        if not batch:
            return
        after = batch[-1].id
        foreign = [row.id for row in batch if not leads_to_website(row.link)]
        if not foreign:
            continue
        await session.execute(
            update(Publication).where(Publication.id.in_(foreign)).values(link=None)
        )
        await _editions_changed(session, foreign)


async def reopen_suggestions(session: AsyncSession, publisher_id: uuid.UUID, now: datetime) -> None:
    """Close the undecided suggestions of a publisher as ``source_changed`` and make all its
    search results due; the works with such a suggestion or a linked edition are searched
    again whatever their type (design: After an import, Optional website)."""
    source = publisher_id.hex
    # The entries are locked before the works (lock order), and closed after them: their
    # counters come last.
    suggested = await review.lock_source(session, TYPE, source)
    linked = await session.scalars(
        select(PublicationWork.work_id)
        .join(Publication, Publication.id == PublicationWork.publication_id)
        .where(Publication.publisher_id == publisher_id, PublicationWork.state == LinkState.LINKED)
        .distinct()
    )
    concerned = sorted({uuid.UUID(value) for value in suggested} | set(linked))
    await session.execute(
        update(PublisherSearch)
        .where(PublisherSearch.publisher_id == publisher_id)
        .values(next_at=now)
    )
    upsert = pg_insert if session.bind.dialect.name == "postgresql" else sqlite_insert
    for start in range(0, len(concerned), 1000):
        statement = upsert(PublisherSearch).values(
            [
                {"publisher_id": publisher_id, "work_id": work_id, "repeat": True, "next_at": now}
                for work_id in concerned[start : start + 1000]
            ]
        )
        await session.execute(
            statement.on_conflict_do_update(
                index_elements=["publisher_id", "work_id"], set_={"repeat": True, "next_at": now}
            )
        )
    await review.close_source(session, TYPE, source, "source_changed")


def leads_to(website: str | None) -> Callable[[str], bool]:
    """Whether a product link leads to this website: only such links of a catalogue are
    shown (spec: publishers, Catalogue file)."""
    origin = origin_of(website)
    return lambda link: origin is not None and on_website(parse_url(link), origin)


async def publisher_removed(session: AsyncSession, publisher_id: uuid.UUID) -> None:
    """Before a publisher is deleted: close its suggestions and remove the publications that
    are no edition of any work; the others keep its name."""
    await review.close_source(session, TYPE, publisher_id.hex, "subject_gone")
    linked = (
        select(PublicationWork.publication_id)
        .where(
            PublicationWork.publication_id == Publication.id,
            PublicationWork.state == LinkState.LINKED,
        )
        .exists()
    )
    own = Publication.publisher_id == publisher_id
    await session.execute(
        delete(Publication).where(own, ~linked).execution_options(synchronize_session=False)
    )
    ids = list(await session.scalars(select(Publication.id).where(own)))
    await _editions_changed(session, ids)


async def _work_deleted(session: AsyncSession, work_id: uuid.UUID) -> None:
    await review.lock_subject(session, SUBJECT, work_id)
    await works.lock_creation(session)
    await works.lock_work(session, work_id)
    await review.close_subject(session, SUBJECT, [work_id], "subject_gone")
    ids = list(
        await session.scalars(
            select(PublicationWork.publication_id).where(PublicationWork.work_id == work_id)
        )
    )
    await session.execute(delete(PublicationWork).where(PublicationWork.work_id == work_id))
    await session.execute(delete(PublisherSearch).where(PublisherSearch.work_id == work_id))
    await _editions_changed(session, ids)


works.on_deleted(_work_deleted)
