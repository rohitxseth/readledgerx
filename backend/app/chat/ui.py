SEARCH_EXAMPLES = ["Sci-fi books", "Books by Ayn Rand", "Books about stoicism"]


def text(content: str, style: str = "default") -> dict:
    return {"type": "text", "content": content, "style": style}


def action_buttons(buttons: list[dict], layout: str = "horizontal") -> dict:
    return {"type": "action_buttons", "layout": layout, "buttons": buttons}


def button(
    label: str, action: str, variant: str = "primary", payload: dict | None = None
) -> dict:
    return {
        "label": label,
        "action": action,
        "variant": variant,
        "payload": payload or {},
    }


def progress(message: str, percent: int | None = None) -> dict:
    return {"type": "progress", "message": message, "percent": percent}


def book_progress_card(progress_data: dict) -> dict:
    return {"type": "book_progress", "data": progress_data}


def book_list(books: list[dict]) -> dict:
    return {"type": "book_list", "books": books}


def composite(elements: list[dict]) -> dict:
    return {"type": "composite", "elements": elements}


def error_frame(message: str) -> dict:
    return {
        "type": "error",
        "message": message,
        "element": composite([text(message, style="error")]),
    }


def help_card() -> dict:
    return {
        "type": "help_card",
        "title": "Here's how I can assist you:",
        "features": [
            {
                "icon": "book-open",
                "title": "Search for books",
                "description": "Find books by title, author, or keyword.",
                "example": '"Search for books by Brandon Sanderson"',
            },
            {
                "icon": "bookmark",
                "title": "Start tracking a book",
                "description": "Add a book to your reading list and track progress.",
                "example": '"Start tracking The Hobbit"',
            },
            {
                "icon": "pen-tool",
                "title": "Log your reading",
                "description": "Record pages you've read or update an existing book.",
                "example": '"Log 20 pages for Dune"',
            },
            {
                "icon": "trending-up",
                "title": "View your reading progress",
                "description": "See how far you are in each book.",
                "example": '"Show my progress"',
            },
            {
                "icon": "calendar",
                "title": "Ask about your reading",
                "description": "Get your pace, totals and likely finish dates.",
                "example": '"How many pages did I read this week?"',
            },
            {
                "icon": "compass",
                "title": "Find your next book",
                "description": "Get picks based on what you've read.",
                "example": '"What should I read next?"',
            },
        ],
    }


def single_book_progress(message: str, progress_data: dict) -> list[dict]:
    return [text(message), book_progress_card(progress_data)]


def spoken(elements: list[dict]) -> str:
    return "\n".join(el["content"] for el in elements if el["type"] == "text")


def on_screen(elements: list[dict]) -> str:
    lines = []
    for element in elements:
        if element["type"] == "book_progress":
            lines.append(describe_book(element["data"]))
        elif element["type"] == "book_list":
            lines.append(f"A list of {len(element['books'])}:")
            lines += [
                f"{number}. {describe_book(book)}"
                for number, book in enumerate(element["books"], start=1)
            ]
    return "\n".join(lines)


def describe_book(book: dict) -> str:
    byline = f"{book['title']} by {', '.join(book.get('authors') or ['unknown'])}"
    if "pages_read" not in book:
        return f"{byline}, {book['page_count']} pages [id {book['google_books_id']}]"
    if not book["pages_read"]:
        return f"{byline}: not started, {book['total_pages']} pages"
    return (
        f"{byline}: {book['pages_read']} of {book['total_pages']} pages "
        f"({int(book['progress_percentage'])}%), "
        f"{book['total_pages'] - book['pages_read']} left, "
        f"last read {str(book['last_read_date'])[:10]}"
    )
