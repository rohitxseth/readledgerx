"""Show reading progress for the user."""

import logging

from app.chat import ui

logger = logging.getLogger(__name__)

DEFINITION = {
    "type": "function",
    "function": {
        "name": "show_progress",
        "description": (
            "Show reading progress. Without arguments, shows all tracked books. "
            "With book_title, shows progress for that specific book. "
            "With filter, shows books by status: completed, in_progress, or not_started."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "book_title": {
                    "type": "string",
                    "description": "Optional: title of a specific book to show progress for.",
                },
                "filter": {
                    "type": "string",
                    "enum": ["completed", "in_progress", "not_started"],
                    "description": "Optional: filter by reading status.",
                },
            },
            "required": [],
        },
    },
}


async def execute(args: dict, context: dict) -> dict:
    """Execute show_progress tool."""
    from app.services.book_resolution_service import BookService
    from app.services.reading_management_service import ReadingService

    book_title = args.get("book_title")
    filter_type = args.get("filter")
    conn = context.get("conn")
    user = context.get("user")

    reading_service = ReadingService(conn)

    # Specific book progress
    if book_title:
        return await _show_book_progress(book_title, user, conn, reading_service)

    # All progress (with optional filter)
    return await _show_all_progress(user, filter_type, reading_service)


async def _show_book_progress(book_title, user, conn, reading_service) -> dict:
    """Show progress for a specific book."""
    from app.services.book_resolution_service import BookService

    logger.info("show_progress: specific book '%s'", book_title)

    book_service = BookService(conn)
    book = await book_service.resolve_book(book_title)

    if not book:
        return {
            "elements": [
                ui.text(
                    f"I couldn't find a book matching **'{book_title}'**.",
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
            "suggestions": ["Search books", "Show all progress"],
            "metadata_updates": {},
        }

    progress = await reading_service.get_book_progress(user.id, book.id)

    if not progress:
        return {
            "elements": [
                ui.text(
                    f"You haven't started reading **'{book.title}'** yet.",
                    style="info",
                ),
                ui.action_buttons(
                    [
                        ui.button(
                            "Start Tracking",
                            "start_tracking",
                            "primary",
                            {"book_title": book.title},
                        ),
                    ]
                ),
            ],
            "suggestions": ["Start tracking", "Show all progress"],
            "metadata_updates": {},
        }

    elements = ui.single_book_progress(
        f"Your progress on **'{book.title}'**:", progress.to_dict()
    )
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
        "suggestions": ["Log pages", "Show all progress", "Search books"],
        "metadata_updates": {"last_book_title": book.title},
    }


async def _show_all_progress(user, filter_type, reading_service) -> dict:
    """Show all reading progress, optionally filtered."""
    logger.info("show_progress: all books, filter=%s", filter_type)

    all_progress = await reading_service.get_all_progress(user.id)

    if not all_progress:
        return {
            "elements": [
                ui.text("You haven't tracked any reading yet!", style="info"),
                ui.action_buttons(
                    [
                        ui.button("Search for a Book", "search_books", "primary"),
                    ]
                ),
            ],
            "suggestions": ["Search books", "Help"],
            "metadata_updates": {},
        }

    # Apply filter
    if filter_type == "completed":
        filtered = [p for p in all_progress if p.progress_percentage >= 100]
        header = "Books you've **completed**:"
        empty_msg = "You haven't completed any books yet. Keep reading!"
    elif filter_type == "in_progress":
        filtered = [p for p in all_progress if 0 < p.progress_percentage < 100]
        header = "Books you're **currently reading**:"
        empty_msg = "You don't have any books in progress."
    elif filter_type == "not_started":
        filtered = [p for p in all_progress if p.progress_percentage == 0]
        header = "Books you've tracked but **not started**:"
        empty_msg = "All your tracked books have some progress!"
    else:
        filtered = all_progress
        header = "Your reading progress:"
        empty_msg = None

    if not filtered and empty_msg:
        return {
            "elements": [
                ui.text(empty_msg, style="info"),
                ui.action_buttons(
                    [
                        ui.button("Show All Progress", "show_progress", "secondary"),
                        ui.button("Search Books", "search_books", "secondary"),
                    ]
                ),
            ],
            "suggestions": ["Show all progress", "Search books"],
            "metadata_updates": {},
        }

    elements = ui.reading_progress_list([p.to_dict() for p in filtered])
    # Replace the header
    if elements and elements[0].get("type") == "text":
        elements[0] = ui.text(header)

    elements.append(
        ui.action_buttons(
            [
                ui.button(
                    "Completed Books",
                    "show_progress",
                    "secondary",
                    {"filter": "completed"},
                ),
                ui.button(
                    "In Progress",
                    "show_progress",
                    "secondary",
                    {"filter": "in_progress"},
                ),
                ui.button("Search Books", "search_books", "secondary"),
            ]
        )
    )

    return {
        "elements": elements,
        "suggestions": ["Log pages", "Search books", "Help"],
        "metadata_updates": {},
    }
