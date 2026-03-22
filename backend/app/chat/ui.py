"""
Chat UI helpers — simple dict builders for Backend-Driven UI elements.

All functions return plain dicts. The frontend renders them as UI widgets.
"""

# =====================================================================
# Atomic UI Elements
# =====================================================================


def text(content: str, style: str = "default") -> dict:
    """Markdown text block. style: default | success | warning | error | info."""
    return {"type": "text", "content": content, "style": style}


def table(
    columns: list,
    rows: list,
    title: str = None,
    total_rows: int = None,
    page: int = 1,
    page_size: int = 10,
    sortable: bool = True,
) -> dict:
    """Data table with optional pagination."""
    return {
        "type": "table",
        "title": title,
        "columns": columns,
        "rows": rows,
        "total_rows": total_rows or len(rows),
        "page": page,
        "page_size": page_size,
        "sortable": sortable,
    }


def action_buttons(buttons: list, layout: str = "horizontal") -> dict:
    """Row of action buttons."""
    return {"type": "action_buttons", "layout": layout, "buttons": buttons}


def button(
    label: str, action: str, variant: str = "primary", payload: dict = None
) -> dict:
    """Single button dict (used inside action_buttons)."""
    return {
        "label": label,
        "action": action,
        "variant": variant,
        "payload": payload or {},
    }


def status_card(title: str, status: str, metrics: list = None) -> dict:
    """Status card. status: success | warning | error | info."""
    return {
        "type": "status_card",
        "title": title,
        "status": status,
        "metrics": metrics or [],
    }


def key_value(items: list, title: str = None) -> dict:
    """Key-value pair display."""
    return {"type": "key_value", "title": title, "items": items}


def progress(message: str, percent: int = None) -> dict:
    """Progress indicator."""
    return {"type": "progress", "message": message, "percent": percent}


def book_card(book: dict) -> dict:
    """Book preview card (title, authors, thumbnail, page count)."""
    return {"type": "book_card", "data": book}


def book_progress_card(progress_data: dict) -> dict:
    """Book progress card (title, pages read, percentage, thumbnail)."""
    return {"type": "book_progress", "data": progress_data}

def book_list(books: list) -> dict:
    """A paginated list/grid of books."""
    return {"type": "book_list", "books": books}


# =====================================================================
# Composite Helpers
# =====================================================================


def composite(elements: list) -> dict:
    """Bundle multiple UI elements into one response."""
    return {"type": "composite", "elements": elements}


def text_response(content: str, style: str = "default") -> dict:
    """Shorthand: single text element wrapped in composite."""
    return composite([text(content, style)])


def error_response(message: str) -> dict:
    """Shorthand: error text wrapped in composite."""
    return composite([text(message, style="error")])


# =====================================================================
# Hardcoded Cards
# =====================================================================

def help_card() -> dict:
    """A beautiful grid card showing available bot features."""
    return {
        "type": "help_card",
        "title": "Here's how I can assist you:",
        "features": [
            {
                "icon": "book-open",
                "title": "Search for books",
                "description": "Find books by title, author, or keyword.",
                "example": '"Search for books by Brandon Sanderson"'
            },
            {
                "icon": "bookmark",
                "title": "Start tracking a book",
                "description": "Add a book to your reading list and track progress.",
                "example": '"Start tracking The Hobbit"'
            },
            {
                "icon": "pen-tool",
                "title": "Log your reading",
                "description": "Record pages you've read or update an existing book.",
                "example": '"Log 20 pages for Dune"'
            },
            {
                "icon": "trending-up",
                "title": "View your reading progress",
                "description": "See stats and progress for books you're reading.",
                "example": '"Show my progress"'
            }
        ]
    }

# =====================================================================
# Domain Formatters
# =====================================================================


def book_preview_list(books: list[dict]) -> list:
    """Format books for preview display."""
    if not books:
        return [text("No books found.", style="info")]

    elements = [text(f"Found **{len(books)}** book(s):")]
    for b in books:
        elements.append(book_card(b))

    elements.append(
        text("Say **track <book title>** to start tracking any of these books.")
    )
    return elements


def reading_progress_list(progress_items: list[dict]) -> list:
    """Format reading progress for display."""
    if not progress_items:
        return [
            text("You haven't tracked any reading yet!", style="info"),
            action_buttons([button("Search for a book", "search_books", "primary")]),
        ]

    elements = [text(f"You're tracking **{len(progress_items)}** book(s):")]
    for p in progress_items:
        elements.append(book_progress_card(p))

    return elements


def single_book_progress(message: str, progress_data: dict) -> list:
    """Format single book progress display."""
    elements = [text(message)]
    if progress_data:
        elements.append(book_progress_card(progress_data))
    return elements


# =====================================================================
# Element Summarizer
# =====================================================================


def summarize_elements(elements: list, include_text: bool = True) -> list[str]:
    """Build a plain-text summary list from BDUI elements.

    Used for DB storage and LLM context enrichment.
    """
    parts: list[str] = []
    for el in elements:
        el_type = el.get("type", "")
        if el_type == "text":
            if include_text:
                parts.append(el.get("content", ""))
        elif el_type == "status_card":
            parts.append(f"[Status: {el.get('title', '')} — {el.get('status', '')}]")
        elif el_type == "table":
            title = el.get("title", "Table")
            row_count = el.get("total_rows", len(el.get("rows", [])))
            parts.append(f"[{title}: {row_count} row(s)]")
        elif el_type == "action_buttons":
            labels = [b.get("label", "") for b in el.get("buttons", [])]
            if labels:
                parts.append(f"[Actions: {', '.join(labels)}]")
        elif el_type == "progress":
            parts.append(f"[Progress: {el.get('message', '')}]")
        elif el_type == "key_value":
            parts.append(f"[Details: {el.get('title', '')}]")
        elif el_type == "book_card":
            data = el.get("data", {})
            parts.append(f"[Book: {data.get('title', 'Unknown')}]")
        elif el_type == "book_progress":
            data = el.get("data", {})
            parts.append(
                f"[Progress: {data.get('title', 'Unknown')} — "
                f"{data.get('progress_percentage', 0)}%]"
            )
    return parts
