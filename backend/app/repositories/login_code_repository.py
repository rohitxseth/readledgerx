from datetime import datetime

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from app.models import login_codes
from app.schemas.models import LoginCode


class LoginCodeRepository:
    def __init__(self, conn: AsyncConnection):
        self.conn = conn

    async def get(self, email: str) -> LoginCode | None:
        stmt = select(login_codes).where(login_codes.c.email == email)
        row = (await self.conn.execute(stmt.with_for_update())).first()
        return LoginCode.model_validate(dict(row._mapping)) if row else None

    async def save(self, email: str, code: LoginCode) -> None:
        values = code.model_dump()
        stmt = insert(login_codes).values(email=email, **values)
        await self.conn.execute(
            stmt.on_conflict_do_update(index_elements=["email"], set_=values)
        )

    async def add_wrong_guess(self, email: str) -> None:
        await self.conn.execute(
            update(login_codes)
            .where(login_codes.c.email == email)
            .values(wrong_guesses=login_codes.c.wrong_guesses + 1)
        )

    async def delete(self, email: str) -> None:
        await self.conn.execute(delete(login_codes).where(login_codes.c.email == email))

    async def delete_sent_before(self, cutoff: datetime) -> None:
        old = select(login_codes.c.email).where(login_codes.c.sent_at < cutoff)
        await self.conn.execute(
            delete(login_codes).where(
                login_codes.c.email.in_(old.with_for_update(skip_locked=True))
            )
        )
