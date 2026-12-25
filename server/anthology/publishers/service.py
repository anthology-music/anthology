"""The publisher registry, the activation gate and the test search (spec: publishers).

Functions work in the caller's transaction. ``PublisherAccess`` (``app.state.publishers``)
holds what the requests to publishers of one server process share.
"""

import asyncio
import json
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from anthology.core.changes import ChangeOperation, ChangeScope, record_audit, record_change
from anthology.core.config import Settings
from anthology.core.language_model import LanguageModel
from anthology.core.request_slots import Clock, Schedule
from anthology.db.types import utcnow
from anthology.jobs import service as jobs
from anthology.jobs.models import PriorityClass
from anthology.publishers import editions, profiles
from anthology.publishers.adapters.base import (
    ConfigError,
    PublisherAdapter,
    missing_code,
    reads_catalogue,
    uses_model,
)
from anthology.publishers.client import ModelUse, PublisherClient, slot_target
from anthology.publishers.errors import Outdated
from anthology.publishers.models import (
    Publisher,
    PublisherCatalogue,
    PublisherPage,
    PublisherProfile,
    PublisherTest,
    TestState,
)
from anthology.publishers.network import Network, PrivateHosts
from anthology.publishers.schemas import ProfileSource, PublisherIn, PublisherPatch
from anthology.publishers.values import (
    origin_of,
    stored_country,
    stored_name,
    stored_website,
    validated_config,
)
from anthology.search.normalize import fold

ENTITY = "publisher"
JOB_TYPE = "publisher_test"
TEST_LIMIT = timedelta(minutes=10)


class PublisherServiceError(Exception):
    """``code``: ``not_found``, ``duplicate_name``, ``adapter_unavailable``,
    ``test_required``, ``terms_required``, ``no_catalogue`` (nothing was imported),
    ``no_catalogue_adapter``, ``import_running`` or ``upload_missing``."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class PublisherAccess:
    def __init__(
        self,
        sessionmaker: async_sessionmaker,
        settings: Settings,
        adapters: dict[str, PublisherAdapter],
        *,
        clock: Clock = utcnow,
        network: Network | None = None,
        language_model: LanguageModel | None = None,
    ) -> None:
        self.sessionmaker = sessionmaker
        self.adapters = adapters
        self.clock = clock
        self.slots = Schedule(sessionmaker, clock)
        self.network = network or Network(PrivateHosts.parse(settings.publishers_private_hosts))
        self.language_model = language_model
        # Uploaded catalogue files; shared by all server processes, like other staged files.
        self.uploads = settings.cache_dir / "staging" / "catalogues"

    def reads_catalogue(self, adapter_type: str) -> bool:
        return reads_catalogue(self.adapters.get(adapter_type))

    def uses_model(self, adapter_type: str) -> bool:
        return uses_model(self.adapters.get(adapter_type))

    def confirming(
        self, publisher_id: uuid.UUID, config_version: int
    ) -> Callable[[], Awaitable[None]]:
        """Checks before a request to the model that the publisher is as the search found it
        and confirmed for the model's host; raises ``Outdated``."""

        async def confirm() -> None:
            async with self.sessionmaker() as session:
                row = (
                    await session.execute(
                        select(
                            Publisher.active,
                            Publisher.config_version,
                            Publisher.confirmed_model_host,
                        ).where(Publisher.id == publisher_id)
                    )
                ).first()
            if row is None:
                raise Outdated("deleted")
            if not row.active:
                raise Outdated("deactivated")
            if row.config_version != config_version:
                raise Outdated("changed")
            if row.confirmed_model_host != self.language_model.host:
                raise Outdated("model_changed")

        return confirm

    def client(
        self,
        publisher_id: uuid.UUID,
        website: str | None,
        rate: int,
        *,
        adapter_type: str,
        share: float = 1.0,
        config_version: int | None = None,
        **options,
    ):
        """A client that asks the website, or reads the catalogue file if the adapter does.
        With ``config_version``, the publisher is checked again before each request to the
        model (every search but a test search)."""
        use = None
        if self.language_model is not None and self.uses_model(adapter_type):
            confirm = (
                None if config_version is None else self.confirming(publisher_id, config_version)
            )
            use = ModelUse(self.language_model, share, confirm)
        return PublisherClient(
            model=use,
            reads_catalogue=self.reads_catalogue(adapter_type),
            sessionmaker=self.sessionmaker,
            slots=self.slots,
            network=self.network,
            publisher_id=publisher_id,
            website=website,
            rate_limit_per_min=rate,
            clock=self.clock,
            **options,
        )

    async def forget(self, publisher_id: uuid.UUID) -> None:
        """Remove the request slot and the uploaded files of a deleted publisher."""
        await self.slots.forget(slot_target(publisher_id))
        await asyncio.to_thread(self._remove_uploads, publisher_id)

    def _remove_uploads(self, publisher_id: uuid.UUID) -> None:
        for path in self.uploads.glob(f"{publisher_id.hex}-*"):
            path.unlink(missing_ok=True)

    async def aclose(self) -> None:
        await self.network.aclose()


async def changed(
    session: AsyncSession,
    publisher_id: uuid.UUID,
    operation: ChangeOperation = ChangeOperation.UPDATE,
) -> None:
    await record_change(
        session,
        entity_type=ENTITY,
        entity_id=publisher_id,
        operation=operation,
        scope=ChangeScope.SHARED,
    )


async def _audit(
    session: AsyncSession,
    publisher_id: uuid.UUID,
    action: str,
    user_id: uuid.UUID,
    diff: dict | None = None,
) -> None:
    await record_audit(
        session,
        entity_type=ENTITY,
        entity_id=publisher_id,
        action=action,
        user_id=user_id,
        diff=diff,
    )


def config_of(publisher: Publisher) -> dict[str, Any]:
    return json.loads(publisher.adapter_config_json)


def status_of(publisher: Publisher, adapters: dict[str, PublisherAdapter]) -> str:
    if publisher.adapter_type not in adapters:
        return "unavailable"
    return "active" if publisher.active else "inactive"


async def get(session: AsyncSession, publisher_id: uuid.UUID, *, lock: bool = False) -> Publisher:
    publisher = await session.get(
        Publisher, publisher_id, with_for_update=lock, populate_existing=True
    )
    if publisher is None:
        raise PublisherServiceError("not_found")
    return publisher


# --- registry -------------------------------------------------------------------------------


def _folded(name: str) -> str:
    return (fold(name) or name.casefold())[:1024]


async def _sort_name(session: AsyncSession, name: str, own: uuid.UUID | None = None) -> str:
    """The folded name, unique among publishers; names without latin letters or digits fold to
    nothing and are compared as written."""
    folded = _folded(name)
    other = await session.scalar(select(Publisher.id).where(Publisher.sort_name == folded))
    if other is not None and other != own:
        raise PublisherServiceError("duplicate_name")
    return folded


def _imported(
    adapters: dict[str, PublisherAdapter], source: ProfileSource
) -> tuple[str, PublisherProfile]:
    """The reference and the row of the profile a new publisher comes from. The document is
    parsed again: its values are the base of later comparisons, whatever the admin edited."""
    profile = profiles.parse(source.document)
    base = {"id": profile.id, "version": profile.version} | profiles.normalise(profile, adapters)
    url = str(profiles.address(source.url)) if source.url else None
    reference = profiles.reference(profile.id, profile.version)
    return reference, PublisherProfile(base_json=json.dumps(base, sort_keys=True), url=url)


async def create(
    session: AsyncSession,
    adapters: dict[str, PublisherAdapter],
    data: PublisherIn,
    user_id: uuid.UUID,
) -> Publisher:
    reference, profile = _imported(adapters, data.profile) if data.profile else (None, None)
    name = stored_name(data.name)
    website = stored_website(data.website)
    config = validated_config(adapters, data.adapter_type, data.adapter_config, website)
    publisher = Publisher(
        id=uuid.uuid4(),
        name=name,
        sort_name=await _sort_name(session, name),
        country=stored_country(data.country),
        website=website,
        adapter_type=data.adapter_type,
        adapter_config_json=json.dumps(config, sort_keys=True),
        rate_limit_per_min=data.rate_limit_per_min,
        active=False,
        config_version=1,
        profile_ref=reference,
    )
    session.add(publisher)
    await session.flush()
    if profile is not None:
        profile.publisher_id = publisher.id
        session.add(profile)
    await changed(session, publisher.id, ChangeOperation.INSERT)
    await _audit(
        session,
        publisher.id,
        "create",
        user_id,
        {
            "name": name,
            "website": website,
            "adapter_type": data.adapter_type,
            "adapter_config": sorted(config),  # names only: a value may contain a key
        }
        | ({"profile": reference} if reference else {}),
    )
    return publisher


async def update_publisher(
    session: AsyncSession,
    adapters: dict[str, PublisherAdapter],
    publisher_id: uuid.UUID,
    data: PublisherPatch,
    user_id: uuid.UUID,
) -> Publisher:
    """Change a publisher. Another website, adapter type or configuration deactivates it until
    a new test search succeeds; another origin also needs a new confirmation of the terms.
    A website given as None is removed."""
    publisher = await get(session, publisher_id, lock=True)
    given = data.model_dump(exclude_unset=True)
    diff: dict[str, Any] = {}

    def put(attribute: str, value: Any) -> None:
        if getattr(publisher, attribute) != value:
            diff[attribute] = [getattr(publisher, attribute), value]
            setattr(publisher, attribute, value)

    if given.get("name") is not None:
        name = stored_name(given["name"])
        publisher.sort_name = await _sort_name(session, name, publisher.id)
        put("name", name)
        if "name" in diff:
            await editions.renamed(session, publisher)
    if "country" in given:
        put("country", stored_country(given["country"]))
    if given.get("rate_limit_per_min") is not None:
        put("rate_limit_per_min", given["rate_limit_per_min"])

    old = (publisher.website, publisher.adapter_type, config_of(publisher))
    old_website, old_type, old_config = old
    website = stored_website(given["website"]) if "website" in given else old_website
    adapter_type = given.get("adapter_type") or publisher.adapter_type
    config = old_config
    if (new := given.get("adapter_config")) is not None:
        config = {key: value for key, value in new.items() if value not in ("", None)}
    # An unchanged configuration is not validated: the adapter may not be installed any more.
    if (website, adapter_type, config) != old:
        config = validated_config(adapters, adapter_type, config, website)
    if (website, adapter_type, config) != old:
        put("website", website)
        put("adapter_type", adapter_type)
        if config != old_config:
            diff["adapter_config"] = sorted(
                key for key in {*config, *old_config} if config.get(key) != old_config.get(key)
            )
            publisher.adapter_config_json = json.dumps(config, sort_keys=True)
        publisher.config_version += 1
        publisher.active = False
        # A confirmation given for another adapter covers reading metadata, not giving pages
        # to a language model.
        to_model = adapter_type != old_type and uses_model(adapters.get(adapter_type))
        if to_model or origin_of(website) != origin_of(old_website):
            publisher.terms_confirmed_by = None
            publisher.terms_confirmed_at = None
            publisher.confirmed_model_host = None
        elif not uses_model(adapters.get(adapter_type)):
            publisher.confirmed_model_host = None
        await session.execute(
            delete(PublisherPage).where(PublisherPage.publisher_id == publisher.id)
        )
        if reads_catalogue(adapters.get(adapter_type)) and website != old_website:
            await _drop_old_links(session, publisher.id, website)
    if diff:
        await changed(session, publisher.id)
        await _audit(session, publisher.id, "update", user_id, diff)
    return publisher


async def _drop_old_links(
    session: AsyncSession, publisher_id: uuid.UUID, website: str | None
) -> None:
    """Links of a catalogue's products are only shown if they lead to the website: after
    another one, suggestions that may hold such a link are closed and their works searched
    again, and the links leave the editions and the last test search."""
    # First: the review entries are locked before anything a decision updates.
    await editions.reopen_suggestions(session, publisher_id, utcnow())
    leads = editions.leads_to(website)
    await editions.drop_foreign_links(session, publisher_id, leads)
    test = await session.get(PublisherTest, publisher_id, populate_existing=True)
    if test is not None:
        hits = json.loads(test.hits_json)
        for hit in hits:
            if hit.get("link") and not leads(hit["link"]):
                hit["link"] = None
        test.hits_json = json.dumps(hits)


async def delete_publisher(
    session: AsyncSession, publisher_id: uuid.UUID, user_id: uuid.UUID
) -> None:
    """With its test search, stored pages and catalogue; the caller forgets the request slot
    after the commit. Editions stay, with the name; open suggestions are closed."""
    publisher = await get(session, publisher_id, lock=True)
    # Suggestions first, jobs afterwards: the lock order of review entries and jobs.
    await editions.publisher_removed(session, publisher_id)
    test = await session.get(PublisherTest, publisher_id, populate_existing=True)
    if test is not None and test.state == TestState.RUNNING and test.job_id is not None:
        await jobs.stop_job(session, test.job_id)
    if publisher.catalogue_job_id is not None:
        await jobs.stop_job(session, publisher.catalogue_job_id)
    import_job = await session.scalar(
        select(PublisherCatalogue.job_id).where(PublisherCatalogue.publisher_id == publisher_id)
    )
    if import_job is not None:
        await jobs.stop_job(session, import_job)
    await changed(session, publisher_id, ChangeOperation.DELETE)
    await _audit(session, publisher_id, "delete", user_id, {"name": publisher.name})
    await session.execute(delete(Publisher).where(Publisher.id == publisher_id))


# --- profiles -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Comparison:
    version: int
    current_version: int
    changes: list[profiles.Change]
    token: str


async def profile_of(session: AsyncSession, publisher_id: uuid.UUID) -> PublisherProfile | None:
    return await session.get(PublisherProfile, publisher_id, populate_existing=True)


async def _required_profile(session: AsyncSession, publisher_id: uuid.UUID) -> PublisherProfile:
    row = await profile_of(session, publisher_id)
    if row is None:
        raise profiles.ProfileError("no_profile")
    return row


async def profile_users(
    session: AsyncSession, profile_id: str, name: str
) -> tuple[list[str], list[str]]:
    """The names of the publishers that use this profile, and of those with this name."""
    same_profile = await session.scalars(
        select(Publisher.name)
        .where(Publisher.profile_ref.startswith(f"{profile_id}@", autoescape=True))
        .order_by(Publisher.sort_name)
    )
    same_name = await session.scalars(
        select(Publisher.name).where(Publisher.sort_name == _folded(name))
    )
    return list(same_profile), list(same_name)


async def remove_profile(
    session: AsyncSession, publisher_id: uuid.UUID, user_id: uuid.UUID
) -> Publisher:
    """The publisher stays as it is."""
    publisher = await get(session, publisher_id, lock=True)
    row = await _required_profile(session, publisher_id)
    reference, publisher.profile_ref = publisher.profile_ref, None
    await session.delete(row)
    await changed(session, publisher_id)
    await _audit(session, publisher_id, "profile_remove", user_id, {"profile": reference})
    return publisher


async def profile_address(session: AsyncSession, publisher_id: uuid.UUID) -> str:
    await get(session, publisher_id)
    row = await _required_profile(session, publisher_id)
    if row.url is None:
        raise profiles.ProfileError("no_address")
    return row.url


def _current(publisher: Publisher) -> dict[str, Any]:
    return {
        "name": publisher.name,
        "country": publisher.country,
        "website": publisher.website,
        "adapter_type": publisher.adapter_type,
        "adapter_config": config_of(publisher),
        "rate_limit_per_min": publisher.rate_limit_per_min,
    }


def _newer(
    adapters: dict[str, PublisherAdapter], base: dict[str, Any], document: str
) -> dict[str, Any]:
    """The base a newer version of the same profile gives."""
    profile = profiles.parse(document)
    if profile.id != base["id"]:
        raise profiles.ProfileError("other_profile")
    if profile.version <= base["version"]:
        raise profiles.ProfileError("not_newer", version=profile.version)
    return {"id": profile.id, "version": profile.version} | profiles.normalise(profile, adapters)


async def compare_profile(
    session: AsyncSession,
    adapters: dict[str, PublisherAdapter],
    publisher_id: uuid.UUID,
    document: str,
) -> Comparison:
    """What a newer version would change; nothing is stored."""
    publisher = await get(session, publisher_id)
    base = json.loads((await _required_profile(session, publisher_id)).base_json)
    new = _newer(adapters, base, document)
    current = _current(publisher)
    return Comparison(
        version=new["version"],
        current_version=base["version"],
        changes=profiles.compare(base, current, new),
        token=profiles.token(base, current, document),
    )


async def update_from_profile(
    session: AsyncSession,
    adapters: dict[str, PublisherAdapter],
    publisher_id: uuid.UUID,
    document: str,
    token: str,
    take: list[str],
    user_id: uuid.UUID,
) -> Publisher:
    """Apply the chosen values of a newer version, under the activation gate like any change.
    The document becomes the new base, so a declined value counts as a local change."""
    publisher = await get(session, publisher_id, lock=True)
    row = await _required_profile(session, publisher_id)
    base = json.loads(row.base_json)
    current = _current(publisher)
    if token != profiles.token(base, current, document):
        raise profiles.ProfileError("changed")
    new = _newer(adapters, base, document)
    offered = {change.field for change in profiles.compare(base, current, new)}
    if not set(take) <= offered:
        raise profiles.ProfileError("unknown_choice")
    taken = sorted(set(take))
    patch = PublisherPatch(**profiles.patch(current, new, taken))
    publisher = await update_publisher(session, adapters, publisher_id, patch, user_id)
    publisher.profile_ref = profiles.reference(new["id"], new["version"])
    row.base_json = json.dumps(new, sort_keys=True)
    row.updated_at = utcnow()
    await changed(session, publisher_id)
    await _audit(
        session,
        publisher_id,
        "profile_update",
        user_id,
        {"from": base["version"], "to": new["version"], "taken": taken},
    )
    return publisher


# --- activation -----------------------------------------------------------------------------


async def require_catalogue(session: AsyncSession, publisher_id: uuid.UUID) -> None:
    """Before the first import a catalogue can neither be tested nor activated."""
    generation = await session.scalar(
        select(PublisherCatalogue.generation).where(PublisherCatalogue.publisher_id == publisher_id)
    )
    if generation is None:
        raise PublisherServiceError("no_catalogue")


async def activate(
    session: AsyncSession,
    access: PublisherAccess,
    publisher_id: uuid.UUID,
    terms_confirmed: bool,
    user_id: uuid.UUID,
) -> Publisher:
    """Needs a successful test search of the current configuration and, if the publisher's
    site is queried, the confirmation of its terms of use."""
    publisher = await get(session, publisher_id, lock=True)
    if publisher.adapter_type not in access.adapters:
        raise PublisherServiceError(
            missing_code(access.adapters, publisher.adapter_type, "adapter_unavailable")
        )
    queried = not access.reads_catalogue(publisher.adapter_type)
    if not queried:
        await require_catalogue(session, publisher_id)
    test = await session.get(PublisherTest, publisher_id, populate_existing=True)
    if (
        test is None
        or test.state != TestState.OK
        or test.config_version != publisher.config_version
    ):
        raise PublisherServiceError("test_required")
    values: dict[str, Any] = {"active": True}
    # The confirmation of a publisher whose pages a model reads names the model's host.
    host = access.language_model.host if access.uses_model(publisher.adapter_type) else None
    unconfirmed = publisher.terms_confirmed_at is None or (
        host is not None and publisher.confirmed_model_host != host
    )
    if queried and unconfirmed:
        if not terms_confirmed:
            raise PublisherServiceError("terms_required")
        values |= {
            "terms_confirmed_by": user_id,
            "terms_confirmed_at": access.clock(),
            "confirmed_model_host": host,
        }
    elif publisher.active:
        return publisher
    # Only if the configuration is still the tested one (SQLite has no row locks).
    result = await session.execute(
        update(Publisher)
        .where(Publisher.id == publisher_id, Publisher.config_version == publisher.config_version)
        .values(values)
    )
    if not result.rowcount:
        raise PublisherServiceError("test_required")
    await changed(session, publisher_id)
    await _audit(
        session,
        publisher_id,
        "activate",
        user_id,
        {"terms_confirmed": "terms_confirmed_at" in values},
    )
    return await get(session, publisher_id)


async def deactivate(
    session: AsyncSession, publisher_id: uuid.UUID, user_id: uuid.UUID
) -> Publisher:
    publisher = await get(session, publisher_id, lock=True)
    if publisher.active:
        publisher.active = False
        await changed(session, publisher_id)
        await _audit(session, publisher_id, "deactivate", user_id)
    return publisher


async def confirm_model_host(access: PublisherAccess) -> None:
    """At the start: publishers that were confirmed for another host of the language model
    are deactivated and their confirmation is removed (spec: publishers, Terms of use for a
    language model). Processes that start together do it once."""
    model = access.language_model
    types = [name for name in access.adapters if access.uses_model(name)]
    if model is None or not types:
        return
    outdated = (
        Publisher.adapter_type.in_(types),
        Publisher.terms_confirmed_at.is_not(None),
        or_(
            Publisher.confirmed_model_host.is_(None),
            Publisher.confirmed_model_host != model.host,
        ),
    )
    async with access.sessionmaker() as session, session.begin():
        # Locked in the order of their ids; a process that waited sees what was done.
        ids = list(
            await session.scalars(
                select(Publisher.id).where(*outdated).order_by(Publisher.id).with_for_update()
            )
        )
        for publisher_id in ids:
            result = await session.execute(
                update(Publisher)
                .where(Publisher.id == publisher_id, *outdated)
                .values(
                    active=False,
                    terms_confirmed_by=None,
                    terms_confirmed_at=None,
                    confirmed_model_host=None,
                    config_version=Publisher.config_version + 1,
                )
            )
            if not result.rowcount:
                continue
            await changed(session, publisher_id)
            await _audit(session, publisher_id, "model_host_changed", None)


# --- test search ----------------------------------------------------------------------------


def overdue(test: PublisherTest, now: datetime) -> bool:
    return test.state == TestState.RUNNING and test.started_at + TEST_LIMIT < now


async def current_test(
    session: AsyncSession, access: PublisherAccess, publisher_id: uuid.UUID
) -> PublisherTest | None:
    """The last test search; one still running after its time limit (e.g. its job is paused)
    ends here as ``timeout``."""
    await get(session, publisher_id)
    test = await session.get(PublisherTest, publisher_id, populate_existing=True)
    if test is None or not overdue(test, access.clock()):
        return test
    result = await session.execute(
        update(PublisherTest)
        .where(
            PublisherTest.publisher_id == publisher_id,
            PublisherTest.state == TestState.RUNNING,
            PublisherTest.job_id == test.job_id,
        )
        .values(state=TestState.FAILED, code="timeout")
    )
    if result.rowcount:
        if test.job_id is not None:
            await jobs.stop_job(session, test.job_id)
        await changed(session, publisher_id)
    return await session.get(PublisherTest, publisher_id, populate_existing=True)


async def start_test(
    session: AsyncSession,
    access: PublisherAccess,
    publisher_id: uuid.UUID,
    title: str,
    person: str | None,
    user_id: uuid.UUID,
) -> PublisherTest:
    """Start a test search, or return the running one. The start is a conditional write, so
    two processes cannot start two."""
    publisher = await get(session, publisher_id, lock=True)
    if publisher.adapter_type not in access.adapters:
        raise PublisherServiceError(
            missing_code(access.adapters, publisher.adapter_type, "adapter_unavailable")
        )
    validated_config(
        access.adapters, publisher.adapter_type, config_of(publisher), publisher.website
    )
    if access.reads_catalogue(publisher.adapter_type):
        await require_catalogue(session, publisher_id)
    title = " ".join(title.split())
    if not title:
        raise ConfigError("title", "required")
    now = access.clock()
    previous = await session.get(PublisherTest, publisher_id, populate_existing=True)
    stale_job = previous.job_id if previous is not None and overdue(previous, now) else None
    values = {
        "job_id": None,
        "query_title": title,
        "query_person": " ".join((person or "").split()) or None,
        "config_version": publisher.config_version,
        "website": publisher.website,
        "adapter_type": publisher.adapter_type,
        "adapter_config_json": publisher.adapter_config_json,
        "started_at": now,
        "state": TestState.RUNNING,
        "code": None,
        "detail": None,
        "hits_json": "[]",
        "requests_json": "[]",
    }
    claimed = await session.execute(
        update(PublisherTest)
        .where(
            PublisherTest.publisher_id == publisher_id,
            or_(
                PublisherTest.state != TestState.RUNNING,
                PublisherTest.started_at < now - TEST_LIMIT,
            ),
        )
        .values(values)
        .execution_options(synchronize_session=False)
    )
    if not claimed.rowcount:
        insert = pg_insert if session.bind.dialect.name == "postgresql" else sqlite_insert
        claimed = await session.execute(
            insert(PublisherTest)
            .values(publisher_id=publisher_id, **values)
            .on_conflict_do_nothing(index_elements=["publisher_id"])
        )
    if claimed.rowcount:
        if stale_job is not None:
            await jobs.stop_job(session, stale_job)
        job = await jobs.create_job(
            session,
            type_=JOB_TYPE,
            title=f"Test search: {publisher.name}",
            items=[publisher.name],
            created_by=user_id,
            params={"publisher_id": str(publisher_id)},
            priority_class=PriorityClass.INTERACTIVE,
        )
        await session.execute(
            update(PublisherTest)
            .where(PublisherTest.publisher_id == publisher_id)
            .values(job_id=job.id)
        )
        await changed(session, publisher_id)
        await _audit(session, publisher_id, "test", user_id)
    return await session.get_one(PublisherTest, publisher_id, populate_existing=True)
