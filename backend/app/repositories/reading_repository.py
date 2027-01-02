from contextlib import AbstractAsyncContextManager
from datetime import UTC, date, datetime
from operator import attrgetter
from uuid import UUID

from sqlalchemy import (
    Delete,
    Row,
    Select,
    Table,
    Update,
    delete,
    desc,
    func,
    insert,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.ext.asyncio import AsyncConnection

from app.domain.mappers import BookProgressMapper, ReadingSessionMapper
from app.models import books, reading_removals, reading_sessions
from app.schemas.models import (
    BookProgress,
    DailyPages,
    LogAction,
    ReadingSession,
    UndoneChange,
)


def _progress_query(user_id: UUID) -> Select:
    return (
        select(
            books.c.id.label("book_id"),
            books.c.title,
            books.c.authors,
            books.c.page_count.label("total_pages"),
            books.c.thumbnail_url,
            books.c.google_volume_id,
            func.sum(reading_sessions.c.pages).label("pages_read"),
            func.max(reading_sessions.c.read_on).label("last_read_date"),
            func.max(reading_sessions.c.created_at).label("last_session_at"),
        )
        .select_from(
            reading_sessions.join(books, reading_sessions.c.book_id == books.c.id)
        )
        .where(reading_sessions.c.user_id == user_id)
        .group_by(
            books.c.id,
            books.c.title,
            books.c.authors,
            books.c.page_count,
            books.c.thumbnail_url,
            books.c.google_volume_id,
        )
    )


def _newest(table: Table, user_id: UUID) -> Select:
    return (
        select(table)
        .where(table.c.user_id == user_id)
        .order_by(desc(table.c.created_at), desc(table.c.id))
        .limit(1)
    )


class ReadingRepository:
    def __init__(self, conn: AsyncConnection):
        self.conn = conn

    async def create_session(
        self,
        user_id: UUID,
        book_id: UUID,
        pages_read: int,
        session_date: date | None = None,
    ) -> ReadingSession:
        session_date = session_date or datetime.now(UTC)
        if isinstance(session_date, datetime):
            session_date = session_date.date()

        stmt = (
            insert(reading_sessions)
            .values(
                user_id=user_id,
                book_id=book_id,
                pages=pages_read,
                read_on=session_date,
                created_at=func.clock_timestamp(),
            )
            .returning(reading_sessions)
        )
        row = (await self.conn.execute(stmt)).first()
        return ReadingSessionMapper.from_db(dict(row._mapping))

    async def get_book_progress(
        self, user_id: UUID, book_id: UUID
    ) -> BookProgress | None:
        stmt = _progress_query(user_id).where(reading_sessions.c.book_id == book_id)
        row = (await self.conn.execute(stmt)).first()
        return BookProgressMapper.from_db(dict(row._mapping)) if row else None

    async def get_all_progress(self, user_id: UUID) -> list[BookProgress]:
        stmt = _progress_query(user_id).order_by(
            desc("last_read_date"), desc("last_session_at")
        )
        result = await self.conn.execute(stmt)
        return [BookProgressMapper.from_db(dict(row._mapping)) for row in result]

    async def get_recent_sessions(
        self, user_id: UUID, limit: int
    ) -> list[ReadingSession]:
        stmt = (
            select(reading_sessions)
            .where(reading_sessions.c.user_id == user_id, reading_sessions.c.pages > 0)
            .order_by(desc(reading_sessions.c.created_at))
            .limit(limit)
        )
        rows = await self.conn.execute(stmt)
        return [ReadingSessionMapper.from_db(dict(row._mapping)) for row in rows]

    async def get_daily_pages(
        self,
        user_id: UUID,
        start: date | None,
        end: date,
        book_id: UUID | None = None,
    ) -> list[DailyPages]:
        stmt = (
            select(
                books.c.title,
                reading_sessions.c.read_on,
                func.sum(reading_sessions.c.pages).label("pages"),
            )
            .select_from(
                reading_sessions.join(books, reading_sessions.c.book_id == books.c.id)
            )
            .where(
                reading_sessions.c.user_id == user_id,
                reading_sessions.c.pages > 0,
                reading_sessions.c.read_on <= end,
            )
            .group_by(books.c.title, reading_sessions.c.read_on)
            .order_by(reading_sessions.c.read_on)
        )
        if start:
            stmt = stmt.where(reading_sessions.c.read_on >= start)
        if book_id:
            stmt = stmt.where(reading_sessions.c.book_id == book_id)
        return [DailyPages(**row._mapping) for row in await self.conn.execute(stmt)]

    async def reduce_reading_progress(
        self,
        user_id: UUID,
        book_id: UUID,
        pages_to_reduce: int,
        action: LogAction = "reduce",
    ) -> int:
        stmt = (
            select(reading_sessions)
            .where(
                reading_sessions.c.user_id == user_id,
                reading_sessions.c.book_id == book_id,
            )
            .order_by(
                desc(reading_sessions.c.read_on), desc(reading_sessions.c.created_at)
            )
        )
        sessions = list(await self.conn.execute(stmt))

        # Take pages off the newest sessions first: delete each one that is
        # used up entirely, and trim the one the reduction ends inside.
        remaining = pages_to_reduce
        changed = []
        to_delete = []
        for session in sessions:
            changed.append(session)
            if session.pages > remaining:
                await self.conn.execute(
                    update(reading_sessions)
                    .where(reading_sessions.c.id == session.id)
                    .values(pages=session.pages - remaining)
                )
                remaining = 0
                break
            to_delete.append(session.id)
            remaining -= session.pages
            if remaining == 0:
                break

        if to_delete:
            await self.conn.execute(
                delete(reading_sessions).where(reading_sessions.c.id.in_(to_delete))
            )
        await self._keep(user_id, book_id, action, changed)
        return pages_to_reduce - remaining

    async def set_reading_progress(
        self,
        user_id: UUID,
        book_id: UUID,
        target_pages: int,
        session_date: date | None = None,
    ) -> None:
        progress = await self.get_book_progress(user_id, book_id)
        difference = target_pages - (progress.pages_read if progress else 0)

        if difference > 0:
            await self.create_session(user_id, book_id, difference, session_date)
        elif difference < 0:
            await self.reduce_reading_progress(user_id, book_id, -difference, "set")
        elif progress:
            await self._keep(user_id, book_id, "set", [])

    async def remove_book_tracking(self, user_id: UUID, book_id: UUID) -> int:
        stmt = (
            delete(reading_sessions)
            .where(
                reading_sessions.c.user_id == user_id,
                reading_sessions.c.book_id == book_id,
            )
            .returning(reading_sessions)
        )
        removed = list(await self.conn.execute(stmt))
        if removed:
            await self._keep(user_id, book_id, "remove", removed)
        return len(removed)

    async def undo_last_change(self, user_id: UUID) -> UndoneChange | None:
        entry = (await self.conn.execute(_newest(reading_sessions, user_id))).first()
        removal = (await self.conn.execute(_newest(reading_removals, user_id))).first()
        last = max(
            filter(None, (entry, removal)), key=attrgetter("created_at"), default=None
        )
        if last is None:
            return None

        table = reading_sessions if last is entry else reading_removals
        deleted = await self.conn.execute(delete(table).where(table.c.id == last.id))
        if not deleted.rowcount:
            return None
        if last is removal:
            await self._put_back(removal)
            session = None
            if removal.action == "replace":
                session = ReadingSessionMapper.from_db(
                    {**removal._mapping, **removal.sessions[0]}
                )
            return UndoneChange(
                action=removal.action, book_id=removal.book_id, session=session
            )
        session = ReadingSessionMapper.from_db(dict(entry._mapping))
        return UndoneChange(action="add", book_id=entry.book_id, session=session)

    async def correct_session(
        self, session_id: UUID, book_id: UUID, pages: int, read_on: date
    ) -> None:
        correction = update(reading_sessions).values(
            book_id=book_id, pages=pages, read_on=read_on
        )
        await self._replace_session(session_id, correction)

    async def delete_session(self, session_id: UUID) -> None:
        await self._replace_session(session_id, delete(reading_sessions))

    async def _replace_session(self, session_id: UUID, change: Update | Delete) -> None:
        this_one = reading_sessions.c.id == session_id
        stmt = select(reading_sessions).where(this_one).with_for_update()
        session = (await self.conn.execute(stmt)).one()
        await self.conn.execute(change.where(this_one))
        await self._keep(session.user_id, session.book_id, "replace", [session])

    def atomic(self) -> AbstractAsyncContextManager:
        return self.conn.begin_nested()

    async def _keep(
        self, user_id: UUID, book_id: UUID, action: LogAction, sessions: list[Row]
    ) -> None:
        await self.conn.execute(
            insert(reading_removals).values(
                user_id=user_id,
                book_id=book_id,
                action=action,
                sessions=[
                    {
                        "id": str(session.id),
                        "pages": session.pages,
                        "read_on": session.read_on.isoformat(),
                        "created_at": session.created_at.isoformat(),
                    }
                    for session in sessions
                ],
                created_at=func.clock_timestamp(),
            )
        )

    async def _put_back(self, removal: Row) -> None:
        if not removal.sessions:
            return
        stmt = upsert(reading_sessions).values(
            [
                {
                    "id": UUID(session["id"]),
                    "user_id": removal.user_id,
                    "book_id": removal.book_id,
                    "pages": session["pages"],
                    "read_on": date.fromisoformat(session["read_on"]),
                    "created_at": datetime.fromisoformat(session["created_at"]),
                }
                for session in removal.sessions
            ]
        )
        await self.conn.execute(
            stmt.on_conflict_do_update(
                index_elements=["id"],
                set_={
                    "book_id": stmt.excluded.book_id,
                    "pages": stmt.excluded.pages,
                    "read_on": stmt.excluded.read_on,
                },
            )
        )
