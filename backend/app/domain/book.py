from dataclasses import dataclass
from datetime import datetime
import uuid as uuid_module


@dataclass
class Book:
    id: uuid_module.UUID
    title: str
    authors: list[str]
    page_count: int
    published_date: str | None = None
    description: str | None = None
    thumbnail_url: str | None = None
    google_books_id: str | None = None
    created_at: datetime | None = None

    @classmethod
    def from_db(cls, row: dict) -> "Book":
        authors = row.get("authors", [])
        if isinstance(authors, str):
            authors = [authors]

        return cls(
            id=row["id"],
            title=row["title"],
            authors=authors or [],
            page_count=row.get("page_count", 0),
            published_date=row.get("published_date") or row.get("published_year"),
            description=row.get("description"),
            thumbnail_url=row.get("thumbnail_url"),
            google_books_id=row.get("google_books_id") or row.get("google_volume_id"),
            created_at=row.get("created_at"),
        )

    @classmethod
    def from_google_books(cls, data: dict) -> "Book":
        volume_info = data.get("volumeInfo", {})

        return cls(
            id=uuid_module.uuid4(),
            title=volume_info.get("title", "Unknown"),
            authors=volume_info.get("authors", []),
            page_count=volume_info.get("pageCount", 0),
            published_date=volume_info.get("publishedDate"),
            description=volume_info.get("description"),
            thumbnail_url=volume_info.get("imageLinks", {}).get("thumbnail"),
            google_books_id=data.get("id"),
        )

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "title": self.title,
            "authors": self.authors,
            "page_count": self.page_count,
            "published_date": self.published_date,
            "description": self.description,
            "thumbnail_url": self.thumbnail_url,
            "google_books_id": self.google_books_id,
        }
