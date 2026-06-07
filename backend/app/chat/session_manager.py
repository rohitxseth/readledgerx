"""Session Manager — conversation sessions backed by PostgreSQL.

Uses SQLAlchemy async engine and Core table definitions.
"""

import logging
from datetime import datetime, timezone

from sqlalchemy import select, insert, update

from app.database import async_engine
from app.models import chat_sessions, chat_messages

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------
# Session CRUD
# --------------------------------------------------------------------


async def create_session(
    user_id: str,
    session_name: str | None = None,
) -> dict:
    """Create a new conversation session."""
    try:
        now = datetime.now(timezone.utc)
        if not session_name:
            session_name = f"Chat — {now.strftime('%Y-%m-%d %H:%M')}"

        async with async_engine.begin() as conn:
            stmt = (
                insert(chat_sessions)
                .values(
                    user_id=user_id,
                    name=session_name,
                    metadata={},
                    message_count=0,
                    is_active=True,
                    created_at=now,
                    updated_at=now,
                )
                .returning(
                    chat_sessions.c.id,
                    chat_sessions.c.user_id,
                    chat_sessions.c.name,
                    chat_sessions.c.metadata,
                    chat_sessions.c.message_count,
                    chat_sessions.c.is_active,
                    chat_sessions.c.created_at,
                    chat_sessions.c.updated_at,
                )
            )
            result = await conn.execute(stmt)
            row = result.first()
            if row:
                session = dict(row._mapping)
                logger.info("session: created %s for user=%s", session["id"], user_id)
                return session
            return {}
    except Exception as e:
        logger.error("Error creating session: %s", e, exc_info=True)
        return {}


async def load_session(session_id: str) -> dict:
    """Load an existing session by ID. Returns {} if not found."""
    try:
        async with async_engine.begin() as conn:
            stmt = select(chat_sessions).where(
                chat_sessions.c.id == session_id,
                chat_sessions.c.is_active == True
            )
            result = await conn.execute(stmt)
            row = result.first()
            return dict(row._mapping) if row else {}
    except Exception as e:
        logger.error("Error loading session: %s", e, exc_info=True)
        return {}


_ALLOWED_SESSION_COLUMNS = frozenset({"metadata", "message_count", "is_active", "name"})


async def update_session(session_id: str, updates: dict) -> bool:
    """Update session fields. Automatically refreshes updated_at."""
    try:
        safe_updates = {"updated_at": datetime.now(timezone.utc)}

        for key, value in updates.items():
            if key not in _ALLOWED_SESSION_COLUMNS:
                logger.warning("Skipping unknown column in session update: %s", key)
                continue
            safe_updates[key] = value

        async with async_engine.begin() as conn:
            stmt = (
                update(chat_sessions)
                .where(chat_sessions.c.id == session_id)
                .values(**safe_updates)
            )
            await conn.execute(stmt)
        return True
    except Exception as e:
        logger.error("Error updating session: %s", e, exc_info=True)
        return False


async def get_user_sessions(user_id: str, limit: int = 50) -> list:
    """Get a user's recent active sessions."""
    try:
        async with async_engine.begin() as conn:
            stmt = (
                select(
                    chat_sessions.c.id,
                    chat_sessions.c.name,
                    chat_sessions.c.message_count,
                    chat_sessions.c.created_at,
                    chat_sessions.c.updated_at,
                )
                .where(
                    chat_sessions.c.user_id == user_id,
                    chat_sessions.c.is_active == True,
                )
                .order_by(chat_sessions.c.updated_at.desc())
                .limit(limit)
            )
            result = await conn.execute(stmt)
            return [dict(row._mapping) for row in result]
    except Exception as e:
        logger.error("Error getting user sessions: %s", e, exc_info=True)
        return []


# --------------------------------------------------------------------
# Message CRUD
# --------------------------------------------------------------------


async def add_message(
    session_id: str,
    role: str,
    content: str | None = None,
    message_type: str = "text",
    ui_payload: dict | None = None,
) -> str:
    """Add a message to a conversation session. Returns message ID."""
    try:
        now = datetime.now(timezone.utc)

        async with async_engine.begin() as conn:
            stmt = (
                insert(chat_messages)
                .values(
                    session_id=session_id,
                    role=role,
                    content=content,
                    message_type=message_type,
                    ui_payload=ui_payload,
                    created_at=now,
                )
                .returning(chat_messages.c.id)
            )
            result = await conn.execute(stmt)
            row = result.first()
            message_id = str(row[0]) if row else ""

            if message_id:
                # Increment message count
                update_stmt = (
                    update(chat_sessions)
                    .where(chat_sessions.c.id == session_id)
                    .values(
                        message_count=chat_sessions.c.message_count + 1,
                        updated_at=now,
                    )
                )
                await conn.execute(update_stmt)
                logger.info(
                    "session: added %s message %s to session %s",
                    role,
                    message_id,
                    session_id,
                )
            return message_id

    except Exception as e:
        logger.error("Error adding message: %s", e, exc_info=True)
        return ""


async def get_conversation_history(session_id: str, limit: int = 50) -> list:
    """Get ordered conversation history for a session (oldest first)."""
    try:
        async with async_engine.begin() as conn:
            stmt = (
                select(
                    chat_messages.c.id,
                    chat_messages.c.session_id,
                    chat_messages.c.role,
                    chat_messages.c.content,
                    chat_messages.c.message_type,
                    chat_messages.c.ui_payload,
                    chat_messages.c.created_at,
                )
                .where(chat_messages.c.session_id == session_id)
                .order_by(chat_messages.c.created_at.asc())
                .limit(limit)
            )
            result = await conn.execute(stmt)
            rows = []
            for row in result:
                data = dict(row._mapping)
                # SQLAlchemy JSONB automatically parses the ui_payload dict, no need for json.loads
                rows.append(data)
            return rows
    except Exception as e:
        logger.error("Error getting conversation history: %s", e, exc_info=True)
        return []
