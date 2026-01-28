import httpx
from app.domain import Book


class GoogleBooksClient:
    BASE_URL = "https://www.googleapis.com/books/v1/volumes"

    async def search_by_title(self, title: str) -> Book | None:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(
                    self.BASE_URL,
                    params={"q": f"intitle:{title}", "maxResults": 5},
                )
                response.raise_for_status()
                data = response.json()
                print(data)

                if data.get("totalItems", 0) == 0:
                    return None

                english_books = [
                    item
                    for item in data.get("items", [])
                    if item.get("volumeInfo", {}).get("language") == "en"
                ]

                if not english_books:
                    return None

                item = english_books[0]
                return Book.from_google_books(item)

        except Exception:
            return None
