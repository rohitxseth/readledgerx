from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import desc, insert, select, update
from sqlalchemy.ext.asyncio import AsyncConnection

from app.models import chat_messages, chat_sessions


async def create_session(conn: AsyncConnection, user_id: UUID) -> dict:
    name = f"Chat — {datetime.now(UTC):%Y-%m-%d %H:%M}"
    stmt = (
        insert(chat_sessions)
        .values(user_id=user_id, name=name, metadata={})
        .returning(chat_sessions)
    )
    return dict((await conn.execute(stmt)).one()._mapping)


async def load_session(conn: AsyncConnection, session_id: UUID) -> dict | None:
    stmt = select(chat_sessions).where(chat_sessions.c.id == session_id)
    row = (await conn.execute(stmt)).first()
    return dict(row._mapping) if row else None


async def save_metadata(
    conn: AsyncConnection, session_id: UUID, metadata: dict
) -> None:
    await conn.execute(
        update(chat_sessions)
        .where(chat_sessions.c.id == session_id)
        .values(metadata=metadata)
    )


async def add_message(
    conn: AsyncConnection,
    session_id: UUID,
    role: str,
    content: str,
    ui_payload: dict | None = None,
    tool_calls: list[dict] | None = None,
) -> str:
    stmt = (
        insert(chat_messages)
        .values(
            session_id=session_id,
            role=role,
            content=content,
            ui_payload=ui_payload,
            tool_calls=tool_calls,
            created_at=datetime.now(UTC),
        )
        .returning(chat_messages.c.id)
    )
    return str((await conn.execute(stmt)).scalar_one())


async def get_conversation_history(
    conn: AsyncConnection, session_id: UUID, limit: int = 20
) -> list[dict]:
    stmt = (
        select(chat_messages)
        .where(chat_messages.c.session_id == session_id)
        .order_by(desc(chat_messages.c.created_at))
        .limit(limit)
    )
    messages = [dict(row._mapping) for row in await conn.execute(stmt)]
    messages.reverse()
    return messages
