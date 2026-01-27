from sqlalchemy.ext.asyncio import AsyncConnection
from sqlalchemy import select, insert, update
from app.models import users
from app.domain import User
from datetime import datetime
import uuid as uuid_module


class UserRepository:
    def __init__(self, conn: AsyncConnection):
        self.conn = conn

    async def get_by_id(self, user_id: uuid_module.UUID) -> User | None:
        stmt = select(users).where(users.c.id == user_id)
        result = await self.conn.execute(stmt)
        row = result.first()
        return User.from_db(dict(row._mapping)) if row else None

    async def get_by_email(self, email: str) -> User | None:
        stmt = select(users).where(users.c.email == email)
        result = await self.conn.execute(stmt)
        row = result.first()
        return User.from_db(dict(row._mapping)) if row else None

    async def create(self, email: str, hashed_password: str) -> User:
        stmt = (
            insert(users)
            .values(email=email, password_hash=hashed_password)
            .returning(users)
        )
        result = await self.conn.execute(stmt)
        row = result.first()
        return User.from_db(dict(row._mapping))

    async def update_last_login(self, user_id: uuid_module.UUID) -> None:
        stmt = (
            update(users)
            .where(users.c.id == user_id)
            .values(last_login_at=datetime.utcnow())
        )
        await self.conn.execute(stmt)

    async def get_chat_history(self, user_id: uuid_module.UUID) -> list[dict]:
        """Retrieve chat history for a user."""
        stmt = select(users.c.chat_history).where(users.c.id == user_id)
        result = await self.conn.execute(stmt)
        row = result.first()
        return row[0] if row else []

    async def update_chat_history(
        self, user_id: uuid_module.UUID, new_messages: list[dict]
    ) -> None:
        current_history = await self.get_chat_history(user_id)

        updated_history = (current_history + new_messages)[-6:]

        stmt = (
            update(users)
            .where(users.c.id == user_id)
            .values(chat_history=updated_history)
        )
        await self.conn.execute(stmt)
