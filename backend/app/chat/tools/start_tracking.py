"""Start tracking a book for the user."""

import logging

from app.chat import ui

logger = logging.getLogger(__name__)

DEFINITION = {
    "type": "function",
    "function": {
        "name": "start_tracking",
        "description": (
            "Start tracking a book. Searches for the book by title, "
            "saves it to the database, and creates an initial reading session. "
            "If the user is already tracking the book, shows current progress."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "book_title": {
                    "type": "string",
                    "description": "Title of the book to start tracking.",
                },
            },
            "required": ["book_title"],
        },
    },
}


async def execute(args: dict, context: dict) -> dict:
    """Execute start_tracking tool."""
    from app.services.book_resolution_service import BookService
    from app.services.reading_management_service import ReadingService

    book_title = args.get("book_title", "")
    conn = context.get("conn")
    user = context.get("user")

    if not book_title:
        return {
            "elements": [
                ui.text(
                    "Which book would you like to start tracking? "
                    "Try: **track Atomic Habits**",
                    style="warning",
                ),
            ],
            "suggestions": ["Search for a book", "Help"],
            "metadata_updates": {},
        }

    logger.info("start_tracking: book_title='%s'", book_title)

    book_service = BookService(conn)
    book = await book_service.resolve_book(book_title)

    if not book:
        return {
            "elements": [
                ui.text(
                    f"I couldn't find a book matching **'{book_title}'**. "
                    "Please try a different title.",
                    style="warning",
                ),
                ui.action_buttons(
                    [
                        ui.button(
                            "Search Books",
                            "search_books",
                            "primary",
                            {"query": book_title},
                        ),
                    ]
                ),
            ],
            "suggestions": ["Search for a book", "Help"],
            "metadata_updates": {},
        }

    reading_service = ReadingService(conn)
    existing_progress = await reading_service.get_book_progress(user.id, book.id)

    if existing_progress:
        logger.info("start_tracking: already tracking '%s'", book.title)
        return {
            "elements": ui.single_book_progress(
                f"You're already tracking **'{book.title}'**!",
                existing_progress.to_dict(),
            ),
            "suggestions": ["Log pages", "Show all progress", "Search books"],
            "metadata_updates": {"last_book_title": book.title},
        }

    await reading_service.add_reading_session(user.id, book.id, 0, None)
    progress = await reading_service.get_book_progress(user.id, book.id)
    logger.info("start_tracking: started tracking '%s'", book.title)

    elements = [
        ui.text(
            f"Great! I've added **'{book.title}'** to your reading list. "
            "Start logging your pages whenever you're ready!",
            style="success",
        ),
    ]
    if progress:
        elements.append(ui.book_progress_card(progress.to_dict()))

    elements.append(
        ui.action_buttons(
            [
                ui.button(
                    "Log Pages", "log_reading", "primary", {"book_title": book.title}
                ),
                ui.button("Show All Progress", "show_progress", "secondary"),
            ]
        )
    )

    return {
        "elements": elements,
        "suggestions": ["Log pages", "Show progress", "Search books"],
        "metadata_updates": {"last_book_title": book.title},
    }
