from sqlalchemy.ext.asyncio import AsyncConnection
from sqlalchemy import select, insert, func
from app.models import books
from app.domain import Book
import uuid as uuid_module


class BookRepository:
    def __init__(self, conn: AsyncConnection):
        self.conn = conn

    async def get_by_id(self, book_id: uuid_module.UUID) -> Book | None:
        stmt = select(books).where(books.c.id == book_id)
        result = await self.conn.execute(stmt)
        row = result.first()
        return Book.from_db(dict(row._mapping)) if row else None

    async def get_by_title(self, title: str) -> Book | None:
        stmt = select(books).where(func.lower(books.c.title).like(f"%{title.lower()}%"))
        result = await self.conn.execute(stmt)
        row = result.first()
        return Book.from_db(dict(row._mapping)) if row else None
