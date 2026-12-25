"""Work assignments in the review list (spec: publishers, Publisher suggestions): what a match
suggests, and applying the decision."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from anthology.publishers import editions
from anthology.publishers.adapters.base import Hit
from anthology.publishers.matching import Match, agree, names, same_person
from anthology.publishers.models import LinkOrigin, LinkState, Publication, Publisher
from anthology.review import service as review
from anthology.review.models import ReviewItem, ReviewOrigin
from anthology.review.schemas import (
    ReviewSummary,
    WorkAssignmentCredit,
    WorkAssignmentEvidence,
    WorkAssignmentFields,
    WorkAssignmentOriginal,
    WorkAssignmentProposal,
    WorkPerson,
)
from anthology.tagging.models import ProvenanceSource
from anthology.works import service as works
from anthology.works.keys import first_name_first
from anthology.works.models import CreditRole, Origin, RelationType, Work, WorkType

FILLABLE = ("instrumentation", "grade", "duration_sec")
# The longest values the work's columns take; longer ones are not suggested.
LENGTHS = {"instrumentation": 128, "grade": 32}
NAME_LENGTH = 512
# Works that have an original.
DERIVED = (WorkType.ARRANGEMENT, WorkType.ADAPTATION)


def values_of(hit: Hit) -> dict[str, str | int]:
    """The product's values that a work can take."""
    values = {name: getattr(hit, name) for name in FILLABLE}
    return {
        name: value
        for name, value in values.items()
        if value not in (None, "") and len(str(value)) <= LENGTHS.get(name, NAME_LENGTH)
    }


async def _person(session: AsyncSession, name: str) -> WorkPerson:
    name = first_name_first(name)[:NAME_LENGTH]
    found = await works.find_persons(session, name)
    if len(found) == 1:
        return WorkPerson(name=found[0].name, person_id=str(found[0].id))
    return WorkPerson(name=name, several=len(found) > 1)


async def _originals(
    session: AsyncSession, title: str, composers: list[str], own_id: uuid.UUID
) -> list[works.FoundWork]:
    """The originals in the library with this title whose composers do not contradict."""
    found = []
    for candidate in await works.find_works(session, title, [WorkType.ORIGINAL]):
        theirs = [p.name for role, p in candidate.credits if role == CreditRole.COMPOSER]
        theirs = names(theirs)
        if candidate.work.id == own_id or (composers and theirs and not agree(composers, theirs)):
            continue
        found.append(candidate)
    return found


async def _credits(session: AsyncSession, work: Work, hit: Hit) -> list[WorkAssignmentCredit]:
    """The arrangers the work does not have, and the composer if it has none."""
    present = (await works.credits_of(session, [work.id])).get(work.id, [])
    wanted: list[tuple[str, str]] = []
    arrangers = [person.name for role, person in present if role == CreditRole.ARRANGER]
    for name in names(hit.arrangers):
        if not any(same_person(name, other) for other in arrangers):
            arrangers.append(name)
            wanted.append(("arranger", name))
    if not any(role == CreditRole.COMPOSER for role, _ in present):
        wanted += [("composer", name) for name in names(hit.composers[:1])]
    return [
        WorkAssignmentCredit(role=role, **(await _person(session, name)).model_dump())
        for role, name in wanted
    ]


async def _original(session: AsyncSession, work: Work, hit: Hit) -> WorkAssignmentOriginal | None:
    """Only for arrangements and adaptations without one, and only if the page names it."""
    if work.type not in DERIVED or not hit.original_title:
        return None
    if await works.has_original(session, work.id):
        return None
    title = hit.original_title[:NAME_LENGTH]
    composers = names(hit.composers[:1])
    found = await _originals(session, title, composers, work.id)
    if not found:
        composer = await _person(session, composers[0]) if composers else None
        return WorkAssignmentOriginal(title=title, composer=composer)
    if len(found) > 1 or await works.closes_cycle(session, work.id, found[0].work.id):
        return None
    return WorkAssignmentOriginal(title=found[0].work.title, work_id=str(found[0].work.id))


async def propose(
    session: AsyncSession,
    work: Work,
    publisher: Publisher,
    publication: Publication,
    hit: Hit,
    match: Match,
    *,
    link: bool,
) -> bool:
    """The entry for a matching product: the edition (``link``) with the empty fields, and the
    missing credits and original. Without anything to change there is no entry. Returns
    whether one was created (the same open, deferred or rejected one suppresses it)."""
    fields = {}
    if link:
        empty = await works.empty_fields(session, work, FILLABLE)
        fields = {name: value for name, value in values_of(hit).items() if name in empty}
    credits = await _credits(session, work, hit)
    original = await _original(session, work, hit)
    if not (link or credits or original):
        return False
    created = await review.propose(
        session,
        [
            review.Proposal(
                type=editions.TYPE,
                subject_type=editions.SUBJECT,
                subject_id=str(work.id),
                origin=ReviewOrigin.LLM if hit.from_model else ReviewOrigin.PUBLISHER,
                confidence=match.confidence,
                proposal=WorkAssignmentProposal(
                    publication_id=str(publication.id),
                    link=link,
                    fields=WorkAssignmentFields(**fields),
                    credits=credits,
                    original=original,
                ).model_dump(),
                summary=ReviewSummary(subject=work.title, proposed=publication.title).model_dump(),
                evidence=WorkAssignmentEvidence(
                    publisher=publisher.name,
                    publisher_id=publisher.id.hex,
                    link=publication.link,
                    excerpts=hit.excerpts,
                ).model_dump(),
                suppression=editions.suppression(work.id, publisher.id, publication.product_key),
                groups={"source": publisher.id.hex},
            )
        ],
    )
    return bool(created)


class WorkAssignmentHandler(review.BaseHandler):
    """Accepting links the edition and adds what the entry shows, all or nothing."""

    type = editions.TYPE

    async def still_applies(self, session: AsyncSession, item: ReviewItem) -> str | None:
        proposal = WorkAssignmentProposal.model_validate(review.proposal(item))
        work_id, publication_id = uuid.UUID(item.subject_id), uuid.UUID(proposal.publication_id)
        if (
            not await works.exists(session, work_id)
            or await session.get(Publication, publication_id) is None
        ):
            return "subject_gone"
        link = await editions.link_of(session, publication_id, work_id)
        # Someone else linked, unlinked or rejected it meanwhile.
        if proposal.link:
            return "source_changed" if link is not None else None
        return None if link is not None and link.state == LinkState.LINKED else "source_changed"

    async def apply(self, session, item, decision, choice, prepared, user_id) -> None:
        proposal = WorkAssignmentProposal.model_validate(review.proposal(item))
        work_id, publication_id = uuid.UUID(item.subject_id), uuid.UUID(proposal.publication_id)
        if decision == review.Decision.REJECT:
            # Rejected additions of a confirmed product keep its link.
            if proposal.link:
                await editions.add_link(
                    session,
                    publication_id,
                    work_id,
                    LinkOrigin.REVIEW,
                    user_id=user_id,
                    state=LinkState.REJECTED,
                )
            return
        await works.lock_creation(session)
        work = await works.lock_work(session, work_id)
        if proposal.link:
            await editions.add_link(
                session, publication_id, work_id, LinkOrigin.REVIEW, user_id=user_id
            )
        await works.fill_empty(
            session,
            work_id,
            proposal.fields.model_dump(exclude_none=True),
            user_id=user_id,
            source=ProvenanceSource.REVIEW,
        )
        for credit in proposal.credits:
            await self._add_credit(session, work_id, credit, user_id)
        if proposal.original is not None:
            await self._add_original(session, work, proposal.original, user_id)

    @staticmethod
    async def _person_id(session: AsyncSession, person: WorkPerson) -> uuid.UUID:
        """The person shown; a new one is looked up again first, so that two entries accepted
        one after the other create it once. So is a person merged or deleted meanwhile."""
        if person.person_id is not None:
            found = await works.get_person(session, uuid.UUID(person.person_id))
            if found is not None:
                return found.id
        named = await works.find_persons(session, person.name)
        if len(named) == 1:
            return named[0].id
        return (await works.find_or_create_person(session, person.name)).id

    async def _add_credit(
        self,
        session: AsyncSession,
        work_id: uuid.UUID,
        credit: WorkAssignmentCredit,
        user_id: uuid.UUID | None,
    ) -> None:
        role = CreditRole(credit.role)
        present = [
            person.name
            for other, person in (await works.credits_of(session, [work_id])).get(work_id, [])
            if other == role
        ]
        # Credited meanwhile: the composer only if the work still has none.
        if (role == CreditRole.COMPOSER and present) or any(
            same_person(credit.name, name) for name in present
        ):
            return
        person_id = await self._person_id(session, credit)
        await works.add_credit(
            session, work_id, person_id, role, origin=Origin.USER, user_id=user_id
        )

    async def _add_original(
        self,
        session: AsyncSession,
        work: Work,
        original: WorkAssignmentOriginal,
        user_id: uuid.UUID | None,
    ) -> None:
        if work.type not in DERIVED or await works.has_original(session, work.id):
            return
        target = None
        if original.work_id is not None:
            target = await works.lock_work(session, uuid.UUID(original.work_id))
        if target is None:
            composers = [original.composer.name] if original.composer else []
            found = await _originals(session, original.title, composers, work.id)
            if len(found) == 1:
                target = found[0].work
            elif not found and original.work_id is None:
                credits = []
                if original.composer:
                    person_id = await self._person_id(session, original.composer)
                    credits = [works.CreditIn(CreditRole.COMPOSER, person_id=person_id)]
                target = await works.create_work(
                    session,
                    {"title": original.title, "type": WorkType.ORIGINAL},
                    user_id=user_id,
                    credits=credits,
                )
        if target is None or await works.closes_cycle(session, work.id, target.id):
            return
        await works.add_relation(
            session, work.id, target.id, RelationType.ARRANGEMENT_OF, user_id=user_id
        )


HANDLERS = (WorkAssignmentHandler,)
