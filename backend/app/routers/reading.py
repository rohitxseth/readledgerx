import datetime as dt
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import Field

from app.core.dependencies import (
    get_book_service,
    get_current_user,
    get_reading_service,
)
from app.core.usage_limits import charge_current_user
from app.routers.books import BookReference
from app.schemas.models import (
    BookProgress,
    EntryRef,
    LogAction,
    ProgressFilter,
    ProgressSort,
    ReadingLogResult,
    ReadingStats,
    StatsPeriod,
    UndoResult,
    User,
)
from app.services.book_service import BookService
from app.services.reading_service import ReadingService

router = APIRouter(tags=["reading"])


class LogReadingRequest(BookReference):
    action: LogAction = "add"
    pages: int | None = None
    percentage: float | None = None
    pages_left: int | None = None
    on_page: int | None = None
    date: dt.date | None = None
    entry: EntryRef | None = Field(
        None, description="With replace, the entry to correct if it isn't the last one."
    )


@router.post(
    "/reading/log",
    response_model=ReadingLogResult,
    dependencies=[Depends(charge_current_user)],
)
async def log_reading(
    body: LogReadingRequest,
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
    return await reading_service.log_reading(
        current_user.id,
        book.id,
        action=body.action,
        pages=body.pages,
        percentage=body.percentage,
        pages_left=body.pages_left,
        on_page=body.on_page,
        session_date=body.date,
        entry=body.entry,
    )


@router.delete("/reading/last", response_model=UndoResult)
async def undo_last_log(
    current_user: User = Depends(get_current_user),
    reading_service: ReadingService = Depends(get_reading_service),
):
    return await reading_service.undo_last_log(current_user.id)


@router.delete("/reading/entry", response_model=UndoResult)
async def delete_entry(
    entry: Annotated[EntryRef, Query()],
    current_user: User = Depends(get_current_user),
    reading_service: ReadingService = Depends(get_reading_service),
):
    return await reading_service.delete_entry(current_user.id, entry)


@router.get("/reading/stats", response_model=ReadingStats)
async def get_stats(
    period: StatsPeriod = Query("this_week"),
    book_id: UUID | None = Query(
        None, description="Only this book, with an estimate of when it's finished."
    ),
    pages_per_day: int | None = Query(
        None, ge=1, description="Estimate from this pace instead of the recent one."
    ),
    finish_by: dt.date | None = Query(
        None, description="Estimate the pace needed to finish by this day."
    ),
    current_user: User = Depends(get_current_user),
    reading_service: ReadingService = Depends(get_reading_service),
):
    return await reading_service.get_stats(
        current_user.id,
        period=period,
        book_id=book_id,
        pages_per_day=pages_per_day,
        finish_by=finish_by,
    )


@router.get("/progress", response_model=list[BookProgress])
async def get_progress(
    filter_by: ProgressFilter | None = Query(None, alias="filter"),
    sort_by: ProgressSort | None = Query(None),
    limit: int | None = Query(
        None, description="At most this many books; 0 or omitted means all."
    ),
    current_user: User = Depends(get_current_user),
    reading_service: ReadingService = Depends(get_reading_service),
):
    return await reading_service.get_all_progress(
        current_user.id, filter_by=filter_by, sort_by=sort_by, limit=limit
    )
