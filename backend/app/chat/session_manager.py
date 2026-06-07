"""Session Manager — conversation sessions backed by PostgreSQL.

Uses SQLAlchemy async engine (same as the rest of ReadLedger).
"""

import json
import logging
from datetime import datetime, timezone

from sqlalchemy import text as sa_text

from app.database import async_engine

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
            result = await conn.execute(
                sa_text(
                    """
                    INSERT INTO chat_sessions (user_id, name, metadata, message_count, is_active, created_at, updated_at)
                    VALUES (:user_id, :name, :metadata, 0, true, :now, :now)
                    RETURNING id, user_id, name, metadata, message_count, is_active, created_at, updated_at
                    """
                ),
                {
                    "user_id": user_id,
                    "name": session_name,
                    "metadata": "{}",
                    "now": now,
                },
            )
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
            result = await conn.execute(
                sa_text(
                    "SELECT * FROM chat_sessions WHERE id = :id AND is_active = true"
                ),
                {"id": session_id},
            )
            row = result.first()
            return dict(row._mapping) if row else {}
    except Exception as e:
        logger.error("Error loading session: %s", e, exc_info=True)
        return {}


_ALLOWED_SESSION_COLUMNS = frozenset({"metadata", "message_count", "is_active", "name"})


async def update_session(session_id: str, updates: dict) -> bool:
    """Update session fields. Automatically refreshes updated_at."""
    try:
        set_parts = ["updated_at = :updated_at"]
        params = {"id": session_id, "updated_at": datetime.now(timezone.utc)}

        for key, value in updates.items():
            if key not in _ALLOWED_SESSION_COLUMNS:
                logger.warning("Skipping unknown column in session update: %s", key)
                continue
            set_parts.append(f"{key} = :{key}")
            params[key] = value

        query = f"UPDATE chat_sessions SET {', '.join(set_parts)} WHERE id = :id"

        async with async_engine.begin() as conn:
            await conn.execute(sa_text(query), params)
        return True
    except Exception as e:
        logger.error("Error updating session: %s", e, exc_info=True)
        return False


async def get_user_sessions(user_id: str, limit: int = 50) -> list:
    """Get a user's recent active sessions."""
    try:
        async with async_engine.begin() as conn:
            result = await conn.execute(
                sa_text(
                    """
                    SELECT id, name, message_count, created_at, updated_at
                    FROM chat_sessions
                    WHERE user_id = :user_id AND is_active = true
                    ORDER BY updated_at DESC
                    LIMIT :limit
                    """
                ),
                {"user_id": user_id, "limit": limit},
            )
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
        ui_json = json.dumps(ui_payload) if ui_payload else None
        now = datetime.now(timezone.utc)

        async with async_engine.begin() as conn:
            result = await conn.execute(
                sa_text(
                    """
                    INSERT INTO chat_messages (session_id, role, content, message_type, ui_payload, created_at)
                    VALUES (:session_id, :role, :content, :message_type, :ui_payload, :now)
                    RETURNING id
                    """
                ),
                {
                    "session_id": session_id,
                    "role": role,
                    "content": content,
                    "message_type": message_type,
                    "ui_payload": ui_json,
                    "now": now,
                },
            )
            row = result.first()
            message_id = str(row[0]) if row else ""

            if message_id:
                # Increment message count
                await conn.execute(
                    sa_text(
                        """
                        UPDATE chat_sessions
                        SET message_count = message_count + 1, updated_at = :now
                        WHERE id = :session_id
                        """
                    ),
                    {"session_id": session_id, "now": now},
                )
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
            result = await conn.execute(
                sa_text(
                    """
                    SELECT id, session_id, role, content, message_type, ui_payload, created_at
                    FROM chat_messages
                    WHERE session_id = :session_id
                    ORDER BY created_at ASC
                    LIMIT :limit
                    """
                ),
                {"session_id": session_id, "limit": limit},
            )
            rows = []
            for row in result:
                data = dict(row._mapping)
                # Parse ui_payload JSON
                if data.get("ui_payload") and isinstance(data["ui_payload"], str):
                    try:
                        data["ui_payload"] = json.loads(data["ui_payload"])
                    except (json.JSONDecodeError, TypeError):
                        pass
                rows.append(data)
            return rows
    except Exception as e:
        logger.error("Error getting conversation history: %s", e, exc_info=True)
        return []
