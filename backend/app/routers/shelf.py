from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from typing import List, Optional
import datetime

router = APIRouter(
    prefix="/shelf",
    tags=["shelf"],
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
    return MOCK_COMPLETED

@router.get("/tracking", response_model=List[ReadingStatus])
async def get_tracking_books(user_email: str = "test@test.com"):
    return MOCK_TRACKING

@router.post("/track")
async def track_book(request: TrackRequest):
    return {"message": "Book added to tracking successfully"}

@router.post("/finish")
async def finish_book(request: FinishRequest):
    return {"message": "Book marked as finished successfully"}

@router.post("/update-progress")
async def update_progress(book_id: int, progress: int):
    return {"message": f"Progress updated to {progress}%"}
