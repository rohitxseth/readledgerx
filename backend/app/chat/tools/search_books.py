"""Search for books by title, author, or general query."""

import logging

from app.chat import ui

logger = logging.getLogger(__name__)

DEFINITION = {
    "type": "function",
    "function": {
        "name": "search_books",
        "description": (
            "Search for books by title, author name, or general query. "
            "Returns book preview cards with title, authors, thumbnail, and page count. "
            "Use search_by='author' to search by author name, 'title' for title search."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Search term — book title, author name, or general query.",
                },
                "search_by": {
                    "type": "string",
                    "enum": ["title", "author"],
                    "description": "Optional: 'title' or 'author' for targeted search.",
                },
            },
            "required": ["query"],
        },
    },
}


async def execute(args: dict, context: dict) -> dict:
    """Execute book search."""
    from app.integrations.google_books import GoogleBooksClient

    query = args.get("query", "")
    search_by = args.get("search_by")

    if not query:
        return {
            "elements": [
                ui.text("Please provide a search term.", style="warning"),
            ],
            "suggestions": ["Help"],
            "metadata_updates": {},
        }

    logger.info("search_books: query='%s' search_by=%s", query, search_by)

    client = GoogleBooksClient()
    books = await client.search_books(query, search_by)

    if not books:
        return {
            "elements": [
                ui.text(
                    f"No books found matching '{query}'. Try a different search term.",
                    style="info",
                ),
            ],
            "suggestions": ["Search for another book", "Help"],
            "metadata_updates": {},
        }

    logger.info("search_books: found %d books", len(books))

    if search_by == "author":
        header = f"Books by **{query}**:"
    else:
        header = f"Books matching **'{query}'**:"

    elements = [ui.text(header)]
    for book in books:
        elements.append(ui.book_card(book.to_dict()))

    elements.append(
        ui.text("Say **track <book title>** to start tracking any of these books.")
    )

    return {
        "elements": elements,
        "suggestions": ["Track a book", "Search another", "Show my progress"],
        "metadata_updates": {},
    }
