from typing import Self

from fastapi import APIRouter, Depends, Query
from pydantic import AliasChoices, BaseModel, Field, model_validator

from app.core.dependencies import (
    get_book_service,
    get_current_user,
    get_reading_service,
)
from app.core.usage_limits import charge_current_user
from app.schemas.models import Book, TrackingResult, User
from app.services.book_service import BookService
from app.services.reading_service import ReadingService

router = APIRouter(prefix="/books", tags=["books"])


class BookReference(BaseModel):
    title: str | None = Field(None, max_length=300)
    author: str | None = Field(
        None, max_length=300, description="Tells apart books with the same title."
    )
    google_volume_id: str | None = Field(
        None,
        max_length=50,
        validation_alias=AliasChoices("google_volume_id", "google_books_id"),
    )

    @model_validator(mode="after")
    def _names_a_book(self) -> Self:
        if not (self.title or self.google_volume_id):
            raise ValueError("Give a title or a google_volume_id.")
        return self


class TrackRequest(BookReference):
    pages: int = 0


@router.get(
    "/search",
    response_model=list[Book],
    dependencies=[Depends(charge_current_user)],
)
async def search_books(
    q: str = Query(
        ..., max_length=300, description="An author, title, genre or topic."
    ),
    search_by: str | None = Query(
        None, description="'title' or 'author' to narrow the search."
    ),
    author: str | None = Query(
        None, max_length=300, description="With a title in q, finds that one book."
    ),
    book_service: BookService = Depends(get_book_service),
):
    return await book_service.search(q, search_by=search_by, author=author)


@router.post(
    "/track",
    response_model=TrackingResult,
    dependencies=[Depends(charge_current_user)],
)
async def track_book(
    body: TrackRequest,
    current_user: User = Depends(get_current_user),
    book_service: BookService = Depends(get_book_service),
    reading_service: ReadingService = Depends(get_reading_service),
):
    book = await book_service.resolve(
        body.title,
        author=body.author,
        volume_id=body.google_volume_id,
        reader_id=current_user.id,
    )
    return await reading_service.start_tracking(
        current_user.id, book.id, pages=body.pages
    )
