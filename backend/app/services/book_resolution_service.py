from sqlalchemy.ext.asyncio import AsyncConnection
from app.repositories import BookRepository
from app.integrations.google_books import GoogleBooksClient
from app.domain import Book


class BookService:
    def __init__(self, conn: AsyncConnection):
        self.repo = BookRepository(conn)
        self.google_client = GoogleBooksClient()

    async def resolve_book(self, title: str) -> Book | None:
        existing_book = await self.repo.get_by_title(title)
        if existing_book:
            return existing_book

        google_book = await self.google_client.search_by_title(title)
        if not google_book:
            return None

        saved_book = await self.repo.create(google_book)
        return saved_book
