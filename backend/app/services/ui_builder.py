"""UI Builder Service - Construct UI instructions for frontend.

Backend explicitly decides WHEN and WHAT UI to render.
Frontend renders UI ONLY if provided.
"""
from typing import Optional
from app.models import Book


def build_book_progress_card(
    book: Book,
    pages_read: int,
    total_pages: Optional[int],
    progress_percent: Optional[int]
) -> dict:
    """Build BOOK_PROGRESS_CARD UI instruction.
    
    Args:
        book: Book model
        pages_read: Total pages read by user
        total_pages: Book's total page count (may be None)
        progress_percent: Calculated percentage (may be None)
    
    Returns:
        UI instruction dict
    """
    return {
        "type": "BOOK_PROGRESS_CARD",
        "data": {
            "book_id": str(book.id),
            "title": book.title,
            "authors": book.authors or [],
            "thumbnail_url": book.thumbnail_url,
            "pages_read": pages_read,
            "total_pages": total_pages,
            "progress_percent": progress_percent
        },
        "actions": [
            {
                "label": "Add Pages",
                "action": "ADD_READING",
                "payload": {
                    "book_id": str(book.id),
                    "book_title": book.title
                }
            }
        ]
    }


def build_reading_summary_card(
    month: int,
    year: int,
    books_read: int,
    total_pages: int,
    books: list[dict]
) -> dict:
    """Build READING_SUMMARY_CARD UI instruction.
    
    Args:
        month: Month number (1-12)
        year: Year
        books_read: Number of distinct books
        total_pages: Total pages read
        books: List of book summaries with pages
    
    Returns:
        UI instruction dict
    """
    book_summaries = [
        {
            "book_id": str(b["book"].id),
            "title": b["book"].title,
            "thumbnail_url": b["book"].thumbnail_url,
            "pages": b["pages"]
        }
        for b in books
    ]
    
    return {
        "type": "READING_SUMMARY_CARD",
        "data": {
            "month": month,
            "year": year,
            "books_read": books_read,
            "total_pages": total_pages,
            "books": book_summaries
        },
        "actions": []
    }


def build_reading_list_card(sessions: list[dict]) -> dict:
    """Build READING_LIST_CARD UI instruction.
    
    Args:
        sessions: List of recent reading sessions with book info
    
    Returns:
        UI instruction dict
    """
    session_items = [
        {
            "session_id": s["session_id"],
            "book_id": str(s["book"].id),
            "title": s["book"].title,
            "thumbnail_url": s["book"].thumbnail_url,
            "pages": s["pages"],
            "read_on": s["read_on"]
        }
        for s in sessions
    ]
    
    return {
        "type": "READING_LIST_CARD",
        "data": {
            "sessions": session_items
        },
        "actions": []
    }
