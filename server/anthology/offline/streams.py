"""The stream ``offline.marks`` (spec: offline, Marking for offline use): the marks of the
requesting account on the requesting device, in the order they were made."""

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from anthology.library import service as library
from anthology.offline import service
from anthology.offline.models import MarkTarget, OfflineMark
from anthology.offline.schemas import OfflineMarkRow
from anthology.personal_data import playlists
from anthology.sync.feed import ChangeEvent
from anthology.sync.streams import (
    KeyQuery,
    Meta,
    Row,
    RowChange,
    SortKey,
    StreamContext,
    StreamError,
)
from anthology.users import service as users
from anthology.users.service import SessionInfo

KEY = (OfflineMark.created_at, OfflineMark.target_type, OfflineMark.target_id)


def _upsert(row: Row) -> RowChange:
    return RowChange(op="upsert", id=row.id, key=row.key, row=row)


class MarksStream:
    name = "offline.marks"
    entity_types = frozenset({service.MARK, "release", "playlist"})

    def allowed(self, session: SessionInfo) -> bool:
        return True

    def validate(self, params: dict[str, Any]) -> dict[str, Any]:
        if params:
            raise StreamError("invalid_params", "this stream takes no parameters")
        return {}

    def key_query(self, ctx: StreamContext) -> KeyQuery:
        return KeyQuery(
            query=select(OfflineMark).where(
                OfflineMark.user_device_id == ctx.session.user_device_id
            ),
            columns=KEY,
        )

    async def meta(self, db: AsyncSession, ctx: StreamContext) -> Meta:
        total = await db.scalar(
            select(func.count()).where(OfflineMark.user_device_id == ctx.session.user_device_id)
        )
        return Meta(total=total or 0)

    async def _rows(
        self, db: AsyncSession, ctx: StreamContext, marks: list[OfflineMark]
    ) -> list[Row]:
        ids = {kind: [m.target_id for m in marks if m.target_type == kind] for kind in MarkTarget}
        releases = await library.releases_by_id(db, ids[MarkTarget.RELEASE])
        lists = await playlists.by_id(db, ids[MarkTarget.PLAYLIST])
        owners = await users.display_names(db, {playlist.owner_id for playlist in lists.values()})
        rows = []
        for mark in marks:
            fields: dict[str, Any]
            if mark.target_type == MarkTarget.RELEASE:
                release = releases.get(mark.target_id)
                if release is None:
                    continue
                fields = {
                    "title": release.title,
                    "artist": release.album_artist_display,
                    "cover": str(release.front_image_id) if release.front_image_id else None,
                    "track_count": release.track_count,
                }
            else:
                playlist = lists.get(mark.target_id)
                if playlist is None or not playlists.visible(playlist, ctx.session.user_id):
                    continue
                fields = {
                    "title": playlist.name,
                    "owner": owners.get(playlist.owner_id, ""),
                    "track_count": playlist.entry_count,
                }
            # The key of the row binds to the columns again when the next chunk is read.
            key = (mark.created_at, mark.target_type, mark.target_id)
            model = OfflineMarkRow(
                id=str(service.mark_id(mark.user_device_id, mark.target_type, mark.target_id)),
                key=[mark.created_at.isoformat(), mark.target_type.value, str(mark.target_id)],
                target_type=mark.target_type,
                target_id=str(mark.target_id),
                created_at=mark.created_at,
                **fields,
            )
            data = model.model_dump(mode="json", exclude={"id", "key"})
            rows.append(Row(id=model.id, key=key, data=data))
        return rows

    async def rows(
        self, db: AsyncSession, ctx: StreamContext, after: SortKey | None, limit: int
    ) -> list[Row]:
        key_query = self.key_query(ctx)
        query = key_query.query
        condition = key_query.after(after)
        if condition is not None:
            query = query.where(condition)
        marks = list(
            await db.scalars(
                query.order_by(*key_query.ordering())
                .limit(limit)
                .execution_options(populate_existing=True)
            )
        )
        return await self._rows(db, ctx, marks)

    async def changes(
        self, db: AsyncSession, ctx: StreamContext, event: ChangeEvent
    ) -> list[RowChange]:
        if event.entity_type != service.MARK:
            # A renamed or changed album or playlist, if this device has marked it.
            kind = MarkTarget(event.entity_type)
            mark = await service.find_mark(db, ctx.session.user_device_id, kind, event.entity_id)
            if mark is None:
                return []
            return [_upsert(row) for row in await self._rows(db, ctx, [mark])]
        # Another account that used this device shares the scope's device.
        if event.owner_user_id != ctx.session.user_id:
            return []
        # The change names the mark by a derived ID: find it among the device's.
        marks = await db.scalars(
            self.key_query(ctx).query.execution_options(populate_existing=True)
        )
        found = [
            mark
            for mark in marks
            if service.mark_id(mark.user_device_id, mark.target_type, mark.target_id)
            == event.entity_id
        ]
        rows = await self._rows(db, ctx, found)
        if not rows:
            return [RowChange(op="remove", id=str(event.entity_id))]
        return [_upsert(rows[0])]


STREAMS = (MarksStream,)
