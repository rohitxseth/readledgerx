from dataclasses import dataclass
from datetime import datetime
import uuid as uuid_module


@dataclass
class ReadingSession:
    id: uuid_module.UUID
    user_id: uuid_module.UUID
    book_id: uuid_module.UUID
    pages_read: int
    session_date: datetime
    created_at: datetime

    @classmethod
    def from_db(cls, row: dict) -> "ReadingSession":
        return cls(
            id=row["id"],
            user_id=row["user_id"],
            book_id=row["book_id"],
            pages_read=row.get("pages_read") or row.get("pages", 0),
            session_date=row.get("session_date") or row.get("read_on"),
            created_at=row["created_at"],
        )

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "user_id": str(self.user_id),
            "book_id": str(self.book_id),
            "pages_read": self.pages_read,
            "session_date": self.session_date.isoformat() if self.session_date else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


@dataclass
class BookProgress:
    book_id: uuid_module.UUID
    title: str
    authors: list[str]
    total_pages: int
    pages_read: int
    progress_percentage: float
    last_read_date: datetime
    thumbnail_url: str | None = None

    @classmethod
    def from_db(cls, row: dict) -> "BookProgress":
        authors = row.get("authors", [])
        if isinstance(authors, str):
            authors = [authors]

        return cls(
            book_id=row["book_id"],
            title=row["title"],
            authors=authors or [],
            total_pages=row["total_pages"],
            pages_read=row["pages_read"],
            progress_percentage=row["progress_percentage"],
            last_read_date=row["last_read_date"],
            thumbnail_url=row.get("thumbnail_url"),
        )

    def to_dict(self) -> dict:
        return {
            "book_id": str(self.book_id),
            "title": self.title,
            "authors": self.authors,
            "total_pages": self.total_pages,
            "pages_read": self.pages_read,
            "progress_percentage": self.progress_percentage,
            "last_read_date": self.last_read_date.isoformat() if self.last_read_date else None,
            "thumbnail_url": self.thumbnail_url,
        }
