"""Log reading progress for a tracked book."""

import logging
from datetime import datetime, timedelta

from app.chat import ui

logger = logging.getLogger(__name__)

DEFINITION = {
    "type": "function",
    "function": {
        "name": "log_reading",
        "description": (
            "Log reading progress for a tracked book. "
            "Supports adding pages, setting absolute progress, reducing pages, "
            "or removing a book from tracking entirely. "
            "Default action is 'add' (log pages read)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "book_title": {
                    "type": "string",
                    "description": "Title of the book.",
                },
                "action": {
                    "type": "string",
                    "enum": ["add", "set", "reduce", "remove"],
                    "description": (
                        "Action: 'add' (default, log pages read), "
                        "'set' (set absolute page/percentage), "
                        "'reduce' (undo/correct pages), "
                        "'remove' (stop tracking)."
                    ),
                },
                "pages": {
                    "type": "integer",
                    "description": "Number of pages (for add/reduce/set actions).",
                },
                "percentage": {
                    "type": "number",
                    "description": "Percentage progress 0-100 (for set action, alternative to pages).",
                },
                "date": {
                    "type": "string",
                    "description": "Date of reading session: 'today', 'yesterday', or YYYY-MM-DD. Default: today.",
                },
            },
            "required": ["book_title"],
        },
    },
}


def _parse_date(date_str: str | None) -> datetime | None:
    """Parse natural language dates or ISO format."""
    if not date_str:
        return None

    date_str_lower = date_str.lower().strip()
    if date_str_lower == "today":
        return datetime.now()
    elif date_str_lower == "yesterday":
        return datetime.now() - timedelta(days=1)
    else:
        try:
            return datetime.fromisoformat(date_str)
        except ValueError:
            return datetime.now()


async def execute(args: dict, context: dict) -> dict:
    """Execute log_reading tool."""
    from app.services.book_resolution_service import BookService
    from app.services.reading_management_service import ReadingService

    book_title = args.get("book_title", "")
    action = args.get("action", "add")
    pages = args.get("pages")
    percentage = args.get("percentage")
    date_str = args.get("date")
    conn = context.get("conn")
    user = context.get("user")

    if not book_title:
        return {
            "elements": [
                ui.text(
                    "Which book? Try: **I read 50 pages of Harry Potter**",
                    style="warning",
                ),
            ],
            "suggestions": ["Show my progress", "Help"],
            "metadata_updates": {},
        }

    logger.info(
        "log_reading: action=%s book='%s' pages=%s pct=%s",
        action,
        book_title,
        pages,
        percentage,
    )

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
            "suggestions": ["Search books", "Help"],
            "metadata_updates": {},
        }

    reading_service = ReadingService(conn)

    # Handle remove action
    if action == "remove":
        await reading_service.remove_book_tracking(user.id, book.id)
        logger.info("log_reading: removed tracking for '%s'", book.title)
        return {
            "elements": [
                ui.text(
                    f"I've removed **'{book.title}'** from your tracking list.",
                    style="success",
                ),
                ui.action_buttons(
                    [
                        ui.button("Show Progress", "show_progress", "secondary"),
                        ui.button("Search Books", "search_books", "secondary"),
                    ]
                ),
            ],
            "suggestions": ["Show progress", "Search books"],
            "metadata_updates": {},
        }

    # For add/set/reduce, need pages or percentage
    if action != "remove" and not pages and percentage is None:
        return {
            "elements": [
                ui.text(
                    "How many pages? Try: **I read 50 pages** or **I'm at 25%**",
                    style="warning",
                ),
            ],
            "suggestions": ["Help"],
            "metadata_updates": {},
        }

    # Convert percentage to pages if needed
    if percentage is not None and not pages:
        total_pages = book.page_count or 0
        if total_pages == 0:
            return {
                "elements": [
                    ui.text(
                        f"I don't have the total page count for **'{book.title}'**. "
                        "Please use page numbers instead.",
                        style="warning",
                    ),
                ],
                "suggestions": ["Help"],
                "metadata_updates": {},
            }
        pages = int((percentage / 100) * total_pages)

    session_date = _parse_date(date_str)

    try:
        if action == "add":
            await reading_service.add_reading_session(
                user.id, book.id, pages, session_date
            )
            message = f"Logged **{pages} pages** of **'{book.title}'**."
        elif action == "reduce":
            result = await reading_service.reduce_reading_progress(
                user.id, book.id, pages, session_date
            )
            pages_reduced = result.get("pages_reduced", pages)
            message = (
                f"Reduced progress by **{pages_reduced} pages** for **'{book.title}'**."
            )
        elif action == "set":
            await reading_service.set_reading_progress(
                user.id, book.id, pages, session_date
            )
            message = f"Set progress to **page {pages}** for **'{book.title}'**."
        else:
            return {
                "elements": [
                    ui.text(f"Unknown action: {action}", style="error"),
                ],
                "suggestions": ["Help"],
                "metadata_updates": {},
            }
    except ValueError as e:
        return {
            "elements": [
                ui.text(f"Couldn't update progress: {e}", style="error"),
            ],
            "suggestions": ["Show progress", "Help"],
            "metadata_updates": {},
        }

    progress = await reading_service.get_book_progress(user.id, book.id)
    logger.info("log_reading: %s %s pages for '%s'", action, pages, book.title)

    elements = [ui.text(message, style="success")]
    if progress:
        elements.append(ui.book_progress_card(progress.to_dict()))

    elements.append(
        ui.action_buttons(
            [
                ui.button(
                    "Log More Pages",
                    "log_reading",
                    "primary",
                    {"book_title": book.title},
                ),
                ui.button("Show All Progress", "show_progress", "secondary"),
            ]
        )
    )

    return {
        "elements": elements,
        "suggestions": ["Log more pages", "Show progress", "Search books"],
        "metadata_updates": {"last_book_title": book.title},
    }
