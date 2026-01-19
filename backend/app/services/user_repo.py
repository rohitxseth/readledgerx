"""
User repository for database operations.

Handles all user CRUD operations with the database.
Keeps routers thin by encapsulating DB access logic.
"""

from datetime import datetime
from typing import Optional
import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.models import User


async def get_user_by_id(db: AsyncSession, user_id: uuid.UUID) -> Optional[User]:
    """
    Get user by UUID.

    Args:
        db: Database session
        user_id: User UUID

    Returns:
        User object if found, None otherwise
    """
    result = await db.execute(select(User).where(User.id == user_id))
    return result.scalar_one_or_none()


async def get_user_by_email(db: AsyncSession, email: str) -> Optional[User]:
    """
    Get user by email address.

    Args:
        db: Database session
        email: User email address

    Returns:
        User object if found, None otherwise
    """
    result = await db.execute(select(User).where(User.email == email))
    return result.scalar_one_or_none()


async def create_user(
    db: AsyncSession,
    email: str,
    password_hash: Optional[str] = None,
    auth_provider: str = "local",
) -> User:
    """
    Create a new user in the database.

    Args:
        db: Database session
        email: User email address (must be unique)
        password_hash: Hashed password (None for OAuth users)
        auth_provider: Authentication provider (local, google, etc.)

    Returns:
        Created User object
    """
    user = User(
        email=email,
        password_hash=password_hash,
        auth_provider=auth_provider,
        is_active=True,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def update_last_login(db: AsyncSession, user_id: uuid.UUID) -> None:
    """
    Update user's last login timestamp.

    Args:
        db: Database session
        user_id: User UUID
    """
    user = await get_user_by_id(db, user_id)
    if user:
        user.last_login_at = datetime.utcnow()
        await db.commit()


async def deactivate_user(db: AsyncSession, user_id: uuid.UUID) -> bool:
    """
    Deactivate a user account (soft delete).

    Args:
        db: Database session
        user_id: User UUID

    Returns:
        True if user was deactivated, False if not found
    """
    user = await get_user_by_id(db, user_id)
    if user:
        user.is_active = False
        await db.commit()
        return True
    return False
