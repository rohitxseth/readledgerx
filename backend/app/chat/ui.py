from app.schemas.models import BookProgress

SIGN_UP = {"label": "Create account", "action": "sign_up"}


def text(content: str, style: str = "default") -> dict:
    return {"type": "text", "content": content, "style": style}


def button(label: str, action: str, payload: dict) -> dict:
    return {"label": label, "action": action, "payload": payload}


def progress(message: str) -> dict:
    return {"type": "progress", "message": message}


def book_progress_card(progress_data: dict) -> dict:
    return {"type": "book_progress", "data": progress_data}


def book_list(books: list[dict]) -> dict:
    return {"type": "book_list", "books": books}


def composite(elements: list[dict]) -> dict:
    return {"type": "composite", "elements": elements}


def error_frame(
    message: str, style: str = "error", suggestions: list[dict] | None = None
) -> dict:
    return {
        "type": "error",
        "message": message,
        "element": composite([text(message, style=style)]),
        "suggestions": suggestions,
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


def _books(elements: list[dict]) -> list[dict]:
    books = []
    for element in elements:
        if element["type"] == "book_progress":
            books.append(element["data"])
        elif element["type"] == "book_list":
            books += element["books"]
    return books


def books_on(elements: list[dict]) -> set[str]:
    return {describe_book(book) for book in _books(elements)}


def titles_on(elements: list[dict]) -> list[str]:
    return [book["title"] for book in _books(elements)]


def describe_library(reading: list[BookProgress]) -> str:
    finished = [book for book in reading if book.pages_read >= book.total_pages]
    unread = [book for book in reading if not book.pages_read]
    current = [book for book in reading if 0 < book.pages_read < book.total_pages]
    facts = [
        f"They track {len(reading)} books: {len(current) or 'none'} in progress, "
        f"{len(finished) or 'none'} finished, {len(unread) or 'none'} not started.",
        f"Pages read in all: {sum(book.pages_read for book in reading)}.",
    ]
    if current or finished:
        most_read = max(reading, key=lambda book: book.pages_read)
        facts.append(f"Most pages read: {most_read.title}.")
    if current:
        closest = max(current, key=lambda book: book.progress_percentage)
        facts.append(f"Closest to finishing: {closest.title}.")
    return " ".join(facts)


def describe_book(book: dict) -> str:
    byline = f"{book['title']} by {', '.join(book.get('authors') or ['unknown'])}"
    if "pages_read" not in book:
        length = f", {book['page_count']} pages" if book["page_count"] else ""
        return f"{byline}{length} [id {book['google_books_id']}]"
    if not book["pages_read"]:
        return f"{byline}: not started, {book['total_pages']} pages"
    return (
        f"{byline}: {book['pages_read']} of {book['total_pages']} pages "
        f"({int(book['progress_percentage'])}%), "
        f"{book['total_pages'] - book['pages_read']} left, "
        f"last read {str(book['last_read_date'])[:10]}"
    )
