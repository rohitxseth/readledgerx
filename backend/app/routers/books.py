from fastapi import APIRouter, HTTPException, Query
import httpx
from typing import Optional

router = APIRouter(
    prefix="/books",
    tags=["books"],
)

GOOGLE_BOOKS_API_URL = "https://www.googleapis.com/books/v1/volumes"

@router.get("/search")
async def search_books(q: str, startIndex: int = 0, maxResults: int = 20):
    params = {
        "q": q,
        "startIndex": startIndex,
        "maxResults": maxResults
    }
    
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(GOOGLE_BOOKS_API_URL, params=params, timeout=10.0)
            
            if response.status_code != 200:
                print(f"Error from Google Books API: {response.text}")
                raise HTTPException(status_code=response.status_code, detail="Failed to fetch books from Google API")
            
            return response.json()
            
    except Exception as e:
        print(f"Exception calling Google Books API: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error searching books")

@router.get("/{book_id}")
async def get_book_by_id(book_id: str):
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(f"{GOOGLE_BOOKS_API_URL}/{book_id}", timeout=10.0)
            
            if response.status_code != 200:
                print(f"Error from Google Books API: {response.text}")
                raise HTTPException(status_code=response.status_code, detail="Failed to fetch book details from Google API")
            
            return response.json()
            
    except Exception as e:
        print(f"Exception calling Google Books API: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error fetching book details")
