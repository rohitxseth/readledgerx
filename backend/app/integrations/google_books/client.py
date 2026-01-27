import httpx
from app.domain import Book


class GoogleBooksClient:
    BASE_URL = "https://www.googleapis.com/books/v1/volumes"

    async def search_by_title(self, title: str) -> Book | None:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(
                    self.BASE_URL,
                    params={"q": f"intitle:{title}", "maxResults": 1},
                )
                response.raise_for_status()
                data = response.json()

                if data.get("totalItems", 0) == 0:
                    return None

                item = data["items"][0]
                return Book.from_google_books(item)

        except Exception:
            return None
