from contextlib import suppress
from uuid import UUID

from pydantic import ValidationError

from app.core.exceptions import (
    BookResolutionError,
    BusinessLogicError,
    ExternalServiceError,
)
from app.domain.matching import best_edition, best_first, is_same_book
from app.interfaces.client_interfaces import IBookIntelligence, IBookSearchClient
from app.interfaces.repository_interfaces import IBookRepository
from app.schemas.models import Book

DEFAULT_PAGE_COUNT = 500


class BookService:
    def __init__(
        self,
        repo: IBookRepository,
        search_client: IBookSearchClient,
        intelligence: IBookIntelligence,
    ):
        self.repo = repo
        self.search_client = search_client
        self.intelligence = intelligence

    async def search(
        self, query: str, search_by: str | None = None, author: str | None = None
    ) -> list[Book]:
        query = query.strip()
        if not query:
            raise BusinessLogicError("Give something to search for.")
        if author and search_by != "author":
            books = await self._search_for(query, author)
            if book := self._best_match(books, query, author):
                return [book]
        else:
            books = await self.search_client.search_books(query, search_by=search_by)
        return best_first(books, query)

    async def find(self, title: str, author: str | None) -> Book | None:
        return self._best_match(await self._search_for(title, author), title, author)

    async def resolve(
        self,
        title: str | None = None,
        *,
        author: str | None = None,
        volume_id: str | None = None,
        recent_results: list[dict] | None = None,
        reader_id: UUID | None = None,
    ) -> Book:
        if volume_id:
            book = await self.resolve_by_volume_id(volume_id, recent_results)
            if book:
                return book
            if not title:
                raise BookResolutionError(
                    f"No book found with volume id '{volume_id}'."
                )
        if title:
            tracked = await self.repo.get_tracked(reader_id) if reader_id else []
            for book in tracked:
                if is_same_book(book, title, author):
                    return book
            book = await self.resolve_book(title, author, recent_results)
            if book:
                return book
            raise BookResolutionError(f"Couldn't find a book matching '{title}'.")
        raise BookResolutionError("Name a book by title or volume id.")

    async def resolve_by_volume_id(
        self, volume_id: str, recent_results: list[dict] | None = None
    ) -> Book | None:
        for shown in self._shown(recent_results):
            if shown.google_books_id == volume_id:
                return await self._save(shown)

        existing = await self.repo.get_by_google_volume_id(volume_id)
        if existing:
            return existing
        book = await self.search_client.get_volume(volume_id)
        return await self._save(book) if book else None

    async def resolve_book(
        self,
        title: str,
        author: str | None = None,
        recent_results: list[dict] | None = None,
    ) -> Book | None:
        # A book the user was just shown resolves to that exact volume, so the
        # edition (and page count) can't change between search and track.
        for shown in self._shown(recent_results):
            if is_same_book(shown, title, author):
                return await self._save(shown)
        try:
            book = await self._look_up(title, author)
        except ExternalServiceError:
            stored = await self.repo.get_by_title(title)
            if book := self._best_match(stored, title, author):
                return book
            raise
        return await self._save(book) if book else None

    async def _look_up(self, title: str, author: str | None) -> Book | None:
        if not author:
            named = await self.intelligence.normalize_query(title)
            if named and not named.is_valid_book_query:
                return None
            if named:
                title, author = named.title, named.author

        results = await self._search_for(title, author)
        if book := self._best_match(results, title, author):
            return book
        if not results:
            return None
        query = f"{title} by {author}" if author else title
        chosen = await self.intelligence.select_best_match(query, results)
        return chosen and self._best_match(
            results, chosen.title, " ".join(chosen.authors)
        )

    async def _search_for(self, title: str, author: str | None) -> list[Book]:
        query = f"{title} {author}" if author else title
        results = await self.search_client.search_books(query)
        if not author or self._best_match(results, title, author):
            return results
        narrower = await self.search_client.search_books(
            title, search_by="title", author=author
        )
        found = {book.google_books_id: book for book in [*results, *narrower]}
        return list(found.values())

    @staticmethod
    def _best_match(books: list[Book], title: str, author: str | None) -> Book | None:
        editions = [book for book in books if is_same_book(book, title, author)]
        return best_edition(editions, title)

    @staticmethod
    def _shown(recent_results: list[dict] | None) -> list[Book]:
        books = []
        for data in recent_results or []:
            with suppress(ValidationError):
                books.append(Book.model_validate(data))
        return books

    async def _save(self, book: Book) -> Book:
        pages = book.page_count or DEFAULT_PAGE_COUNT
        return await self.repo.save(book.model_copy(update={"page_count": pages}))
