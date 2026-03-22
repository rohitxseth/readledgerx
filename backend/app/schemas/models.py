from pydantic import BaseModel, Field
from datetime import datetime
from uuid import UUID
from typing import Optional, List

class User(BaseModel):
    id: UUID
    email: str
    username: Optional[str] = None
    created_at: datetime
    hashed_password: Optional[str] = None

    @classmethod
    def from_db(cls, row: dict) -> "User":
        return cls(
            id=row["id"],
            email=row["email"],
            username=row.get("username"),
            created_at=row["created_at"],
            hashed_password=row.get("hashed_password") or row.get("password_hash"),
        )


class Book(BaseModel):
    id: UUID
    title: str
    authors: List[str] = Field(default_factory=list)
    page_count: int = 0
    published_date: Optional[str] = None
    description: Optional[str] = None
    thumbnail_url: Optional[str] = None
    google_books_id: Optional[str] = None
    subtitle: Optional[str] = None
    categories: List[str] = Field(default_factory=list)
    language: Optional[str] = None
    created_at: Optional[datetime] = None

    @classmethod
    def from_db(cls, row: dict) -> "Book":
        authors = row.get("authors", [])
        if isinstance(authors, str):
            authors = [authors]

        categories = row.get("categories", [])
        if isinstance(categories, str):
            categories = [categories]

        pub_date = row.get("published_date") or row.get("published_year")
        if pub_date is not None:
            pub_date = str(pub_date)

        return cls(
            id=row["id"],
            title=row["title"],
            authors=authors or [],
            page_count=row.get("page_count", 0),
            published_date=pub_date,
            description=row.get("description"),
            thumbnail_url=row.get("thumbnail_url"),
            google_books_id=row.get("google_books_id") or row.get("google_volume_id"),
            subtitle=row.get("subtitle"),
            categories=categories or [],
            language=row.get("language"),
            created_at=row.get("created_at"),
        )

    @classmethod
    def from_google_books(cls, data: dict, fallback_id: UUID) -> "Book":
        volume_info = data.get("volumeInfo", {})

        pub_date = volume_info.get("publishedDate")
        if pub_date is not None:
            pub_date = str(pub_date)

        return cls(
            id=fallback_id,
            title=volume_info.get("title", "Unknown"),
            authors=volume_info.get("authors", []),
            page_count=volume_info.get("pageCount", 0),
            published_date=pub_date,
            description=volume_info.get("description"),
            thumbnail_url=volume_info.get("imageLinks", {}).get("thumbnail"),
            google_books_id=data.get("id"),
            subtitle=volume_info.get("subtitle"),
            categories=volume_info.get("categories", []),
            language=volume_info.get("language"),
        )


class ReadingSession(BaseModel):
    id: UUID
    user_id: UUID
    book_id: UUID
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


class BookProgress(BaseModel):
    book_id: UUID
    title: str
    authors: List[str]
    total_pages: int
    pages_read: int
    progress_percentage: float
    last_read_date: datetime
    thumbnail_url: Optional[str] = None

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
