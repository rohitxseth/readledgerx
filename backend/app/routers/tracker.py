import logging
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import List

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/tracker",
    tags=["tracker"],
)

class ReadingStatus(BaseModel):
    id: int
    bookDTO: dict
    startDate: str
    progress: int  # 0 to 100 percentage

class CompletedBook(BaseModel):
    id: int
    bookDTO: dict
    startDate: str
    completedDate: str

class TrackRequest(BaseModel):
    bookId: int

class FinishRequest(BaseModel):
    bookId: int

# Mock Data
MOCK_COMPLETED = [
    {
        "id": 1,
        "bookDTO": {
            "title": "The Great Gatsby",
            "author": "F. Scott Fitzgerald",
            "description": "A story of decadence and excess.",
            "img": "https://books.google.com/books/content?id=iO5pApw2JycC&printsec=frontcover&img=1&zoom=1&imgtk=AFLRE70RwN8xV72v5Vq0a9v8f7u3p9a8b1c2d3e4f5g6h7i8j9k0l1m2n3o4p5q6r7s8t9u0v1w2x3y4z5&source=gbs_api"
        },
        "startDate": "2023-01-01",
        "completedDate": "2023-01-15"
    }
]

MOCK_TRACKING = [
    {
        "id": 1,
        "bookDTO": {
            "id": 111,
            "title": "The Hobbit",
            "author": "J.R.R. Tolkien",
            "description": "A great adventure.",
            "img": "https://books.google.com/books/content?id=hFf_tQEACAAJ&printsec=frontcover&img=1&zoom=1&source=gbs_api"
        },
        "startDate": "2023-10-01",
        "progress": 45
    },
    {
        "id": 2,
        "bookDTO": {
            "id": 222,
            "title": "Atomic Habits",
            "author": "James Clear",
            "description": "Tiny Changes, Remarkable Results.",
            "img": "https://books.google.com/books/content?id=f_S_DwAAQBAJ&printsec=frontcover&img=1&zoom=1&source=gbs_api"
        },
        "startDate": "2023-10-05",
        "progress": 12
    }
]

@router.get("/completed", response_model=List[CompletedBook])
async def get_completed_books(user_email: str = "test@test.com"):
    logger.info(f"Fetching completed books for user: {user_email}")
    logger.info(f"Returning {len(MOCK_COMPLETED)} completed books")
    return MOCK_COMPLETED

@router.get("/tracking", response_model=List[ReadingStatus])
async def get_tracking_books(user_email: str = "test@test.com"):
    logger.info(f"Fetching tracking books for user: {user_email}")
    logger.info(f"Returning {len(MOCK_TRACKING)} tracking books")
    return MOCK_TRACKING

@router.post("/track")
async def track_book(request: TrackRequest):
    logger.info(f"Tracking book: book_id={request.bookId}")
    logger.info(f"Book {request.bookId} added to tracking successfully")
    return {"message": "Book added to tracking successfully"}

@router.post("/finish")
async def finish_book(request: FinishRequest):
    logger.info(f"Finishing book: book_id={request.bookId}")
    logger.info(f"Book {request.bookId} marked as finished successfully")
    return {"message": "Book marked as finished successfully"}

@router.post("/update-progress")
async def update_progress(book_id: int, progress: int):
    logger.info(f"Updating progress: book_id={book_id}, progress={progress}%")
    if progress < 0 or progress > 100:
        logger.warning(f"Invalid progress value: {progress}% for book_id={book_id}")
    logger.info(f"Progress updated to {progress}% for book_id={book_id}")
    return {"message": f"Progress updated to {progress}%"}
