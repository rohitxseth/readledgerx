import httpx
import logging
from app.domain import Book


class GoogleBooksClient:
    BASE_URL = "https://www.googleapis.com/books/v1/volumes"

    async def search_by_title(self, title: str) -> Book | None:
        # TEMP DEBUG: Log Google Books API call
        logger = logging.getLogger(__name__)
        logger.debug(f"🌐 Google Books search: '{title}'")
        logger.debug(f"API URL: {self.BASE_URL}")

        try:
            query_params = {"q": f"intitle:{title}", "maxResults": 5}
            logger.debug(f"Query params: {query_params}")

            async with httpx.AsyncClient(timeout=5.0) as client:
                logger.debug("Sending request to Google Books...")
                response = await client.get(
                    self.BASE_URL,
                    params=query_params,
                )
                logger.debug(f"Response status: {response.status_code}")
                response.raise_for_status()

                data = response.json()
                total_items = data.get("totalItems", 0)
                logger.debug(f"Total items found: {total_items}")

                if total_items == 0:
                    logger.debug("No books found in Google Books")
                    return None

                item = data["items"][0]
                logger.debug(
                    f"Using first result: {item.get('volumeInfo', {}).get('title', 'N/A')}"
                )

                book = Book.from_google_books(item)
                logger.debug(f"✓ Book created from Google Books data")
                return book

        except Exception as e:
            logger.error(f"❌ Google Books API error: {str(e)}")
            logger.debug(f"Error type: {type(e).__name__}")
            logger.debug(f"Error details: {e}", exc_info=True)
            return None
