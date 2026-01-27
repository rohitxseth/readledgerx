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

    async def get_by_google_books_id(self, google_books_id: str) -> Book | None:
        stmt = select(books).where(books.c.google_volume_id == google_books_id)
        result = await self.conn.execute(stmt)
        row = result.first()
        return Book.from_db(dict(row._mapping)) if row else None

    async def create(self, book: Book) -> Book:
        stmt = (
            insert(books)
            .values(
                title=book.title,
                authors=book.authors,
                page_count=book.page_count,
                description=book.description,
                thumbnail_url=book.thumbnail_url,
                google_volume_id=book.google_books_id,
            )
            .returning(books)
        )
        result = await self.conn.execute(stmt)
        row = result.first()
        return Book.from_db(dict(row._mapping))
