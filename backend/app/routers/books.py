import logging
from fastapi import APIRouter, HTTPException, Query
import httpx

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/books",
    tags=["books"],
)

GOOGLE_BOOKS_API_URL = "https://www.googleapis.com/books/v1/volumes"

@router.get("/search")
async def search_books(q: str, startIndex: int = 0, maxResults: int = 20):
    logger.info(f"Searching books: query='{q}', startIndex={startIndex}, maxResults={maxResults}")
    params = {
        "q": q,
        "startIndex": startIndex,
        "maxResults": maxResults
    }
    
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(GOOGLE_BOOKS_API_URL, params=params, timeout=10.0)
            
            if response.status_code != 200:
                logger.error(f"Google Books API error: status={response.status_code}, response={response.text[:200]}")
                raise HTTPException(status_code=response.status_code, detail="Failed to fetch books from Google API")
            
            logger.info(f"Successfully searched books for query '{q}'")
            return response.json()
            
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Exception calling Google Books API: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail="Internal server error searching books")

@router.get("/{book_id}")
async def get_book_by_id(book_id: str):
    logger.info(f"Fetching book details: book_id={book_id}")
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(f"{GOOGLE_BOOKS_API_URL}/{book_id}", timeout=10.0)
            
            if response.status_code != 200:
                logger.error(f"Google Books API error: status={response.status_code}, response={response.text[:200]}")
                raise HTTPException(status_code=response.status_code, detail="Failed to fetch book details from Google API")
            
            logger.info(f"Successfully fetched book details for book_id={book_id}")
            return response.json()
            
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Exception calling Google Books API: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail="Internal server error fetching book details")
