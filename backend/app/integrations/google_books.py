import httpx
import uuid
from app.schemas.models import Book


class GoogleBooksClient:
    BASE_URL = "https://www.googleapis.com/books/v1/volumes"
    DEFAULT_PAGE_COUNT = 500

    def _is_valid_book(self, item: dict) -> bool:
        """Check if a book has valid required fields."""
        volume_info = item.get("volumeInfo", {})
        page_count = volume_info.get("pageCount", 0)
        return page_count > 0

    async def search_by_title(self, title: str) -> Book | None:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(
                    self.BASE_URL,
                    params={"q": f"intitle:{title}", "maxResults": 5},
                )
                response.raise_for_status()
                data = response.json()

                if data.get("totalItems", 0) == 0:
                    return None

                english_books = [
                    item
                    for item in data.get("items", [])
                    if item.get("volumeInfo", {}).get("language") == "en"
                ]

                if not english_books:
                    return None

                for item in english_books:
                    if self._is_valid_book(item):
                        return Book.from_google_books(item, uuid.uuid4())

                first_book = Book.from_google_books(english_books[0], uuid.uuid4())
                if first_book.page_count <= 0:
                    first_book.page_count = self.DEFAULT_PAGE_COUNT
                return first_book

        except Exception:
            return None

    async def search_books(
        self, query: str, search_by: str | None = None, max_results: int = 10
    ) -> list[Book]:
        """
        Search for books by query string.

        Args:
            query: Search term (book title, author name, or general search)
            search_by: Optional filter - "title" or "author"
            max_results: Maximum number of results to return (default 10)

        Returns:
            List of Book objects matching the search
        """
        try:
            # Build search query based on search_by parameter
            if search_by == "author":
                search_query = f"inauthor:{query}"
            elif search_by == "title":
                search_query = f"intitle:{query}"
            else:
                search_query = query

            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(
                    self.BASE_URL,
                    params={"q": search_query, "maxResults": max_results},
                )
                response.raise_for_status()
                data = response.json()

                if data.get("totalItems", 0) == 0:
                    return []

                books = []
                for item in data.get("items", []):
                    volume_info = item.get("volumeInfo", {})

                    # Only include English books
                    if volume_info.get("language") != "en":
                        continue

                    book = Book.from_google_books(item, uuid.uuid4())

                    # Set default page count if missing
                    if book.page_count <= 0:
                        book.page_count = self.DEFAULT_PAGE_COUNT

                    books.append(book)

                return books

        except Exception as e:
            return []
