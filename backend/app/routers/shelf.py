from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from typing import List, Optional
import datetime

router = APIRouter(
    prefix="/shelf",
    tags=["shelf"],
)

class Book(BaseModel):
    id: int
    title: str
    author: str
    description: Optional[str] = None
    copies: int
    copiesAvailable: int
    category: str
    img: Optional[str] = None

class HistoryRecord(BaseModel):
    id: int
    userEmail: str
    checkoutDate: str
    returnedDate: str
    title: str
    author: str
    description: str
    img: str

class CheckoutRequest(BaseModel):
    bookId: int

class ReturnRequest(BaseModel):
    bookId: int

# Mock Data
MOCK_HISTORY = [
    {
        "id": 1,
        "userEmail": "test@test.com",
        "checkoutDate": "2023-01-01",
        "returnedDate": "2023-01-15",
        "title": "The Great Gatsby",
        "author": "F. Scott Fitzgerald",
        "description": "A story of decadence and excess.",
        "img": "https://books.google.com/books/content?id=iO5pApw2JycC&printsec=frontcover&img=1&zoom=1&imgtk=AFLRE70RwN8xV72v5Vq0a9v8f7u3p9a8b1c2d3e4f5g6h7i8j9k0l1m2n3o4p5q6r7s8t9u0v1w2x3y4z5&source=gbs_api"
    }
]

MOCK_CHECKOUTS = []

@router.get("/history", response_model=List[HistoryRecord])
async def get_history(user_email: str = "test@test.com"):
    return MOCK_HISTORY

@router.get("/checkouts")
async def get_checkouts(user_email: str = "test@test.com"):
    return MOCK_CHECKOUTS

@router.post("/checkout")
async def checkout_book(request: CheckoutRequest):
    return {"message": "Book checked out successfully"}

@router.post("/return")
async def return_book(request: ReturnRequest):
    return {"message": "Book returned successfully"}

@router.post("/renew")
async def renew_book(request: CheckoutRequest):
    return {"message": "Book renewed successfully"}
