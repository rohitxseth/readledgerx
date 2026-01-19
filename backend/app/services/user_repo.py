from datetime import datetime
from typing import Optional
import uuid
from sqlalchemy.ext.asyncio import AsyncConnection
from sqlalchemy import select, insert, update
from app.models import users


async def get_user_by_id(conn: AsyncConnection, user_id: uuid.UUID) -> Optional[dict]:
    """Get user by ID. Returns dict or None."""
    stmt = select(users).where(users.c.id == user_id)
    result = await conn.execute(stmt)
    user_row = result.first()
    return dict(user_row._mapping) if user_row else None


async def get_user_by_email(conn: AsyncConnection, email: str) -> Optional[dict]:
    """Get user by email. Returns dict or None."""
    stmt = select(users).where(users.c.email == email)
    result = await conn.execute(stmt)
    user_row = result.first()
    return dict(user_row._mapping) if user_row else None


async def create_user(
    conn: AsyncConnection,
    email: str,
    password_hash: Optional[str] = None,
    auth_provider: str = "local",
) -> dict:
    """Create a new user. Returns user dict."""
    stmt = (
        insert(users)
        .values(
            email=email,
            password_hash=password_hash,
            auth_provider=auth_provider,
            is_active=True,
        )
        .returning(users)
    )
    result = await conn.execute(stmt)
    user_row = result.first()
    return dict(user_row._mapping)


async def update_last_login(conn: AsyncConnection, user_id: uuid.UUID) -> None:
    """Update user's last login timestamp."""
    stmt = (
        update(users)
        .where(users.c.id == user_id)
        .values(last_login_at=datetime.utcnow())
    )
    await conn.execute(stmt)


async def deactivate_user(conn: AsyncConnection, user_id: uuid.UUID) -> bool:
    """Deactivate user account. Returns True if user existed."""
    user = await get_user_by_id(conn, user_id)
    if user:
        stmt = update(users).where(users.c.id == user_id).values(is_active=False)
        await conn.execute(stmt)
        return True
    return False
