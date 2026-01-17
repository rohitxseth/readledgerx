"""Chat Router - Main endpoint for RIA chatbot.

Implements the strict request flow:
1. Receive user message
2. Send message (+ context) to LLM for intent parsing
3. Validate JSON intent using Pydantic
4. Route intent via explicit match/case
5. Execute deterministic domain service
6. Build optional UI instruction
7. Return response
"""
import uuid
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.schemas.intents import ChatRequest, ChatResponse, UIInstruction
from app.services.intent_parser import parse_intent, IntentParseError
from app.services import book_service, reading_service, ui_builder

router = APIRouter(
    prefix="/chat",
    tags=["chat"],
)


@router.post("/message", response_model=ChatResponse)
async def process_message(
    request: ChatRequest,
    db: AsyncSession = Depends(get_db)
):
    """Process a chat message and return response with optional UI.
    
    Args:
        request: ChatRequest with user_id, message, and optional context
        db: Database session
    
    Returns:
        ChatResponse with reply, action_taken, and optional ui
    """
    try:
        # Parse user ID
        try:
            user_uuid = uuid.UUID(request.user_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid user_id format")
        
        # Ensure user exists (for demo purposes)
        await reading_service.ensure_user_exists(db, user_uuid)
        
        # Step 1-3: Parse intent using LLM
        try:
            intent = await parse_intent(request.message, request.context)
        except IntentParseError as e:
            return ChatResponse(
                reply=str(e),
                action_taken=None,
                ui=None
            )
        
        # Step 4-6: Route and execute based on intent type
        if intent.intent == "ADD_READING":
            return await handle_add_reading(db, user_uuid, intent)
        
        elif intent.intent == "SHOW_BOOK_PROGRESS":
            return await handle_show_book_progress(db, user_uuid, intent)
        
        elif intent.intent == "SHOW_MONTHLY_SUMMARY":
            return await handle_show_monthly_summary(db, user_uuid, intent)
        
        elif intent.intent == "LIST_RECENT_READS":
            return await handle_list_recent_reads(db, user_uuid, intent)
        
        else:
            return ChatResponse(
                reply="I'm not sure how to help with that. Try telling me what you read or asking about your progress.",
                action_taken=None,
                ui=None
            )
    
    except Exception as e:
        print(f"Error processing message: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error")


async def handle_add_reading(db, user_uuid, intent):
    """Handle ADD_READING intent."""
    # Resolve book
    book = await book_service.resolve_book(db, intent.book_title)
    
    # Add reading session
    session = await reading_service.add_reading(
        db=db,
        user_id=user_uuid,
        book_id=book.id,
        pages=intent.pages,
        read_on=intent.date
    )
    
    return ChatResponse(
        reply=f"Added {intent.pages} pages to {book.title}. Keep it up! 📚",
        action_taken="ADD_READING",
        ui=None  # No UI for add reading, just confirmation
    )


async def handle_show_book_progress(db, user_uuid, intent):
    """Handle SHOW_BOOK_PROGRESS intent."""
    # Resolve book
    book = await book_service.resolve_book(db, intent.book_title)
    
    # Get progress
    progress = await reading_service.get_book_progress(
        db=db,
        user_id=user_uuid,
        book_id=book.id
    )
    
    # Build reply text
    if progress["progress_percent"] is not None:
        reply = f"You're {progress['progress_percent']}% through {book.title} ({progress['pages_read']} of {progress['total_pages']} pages)."
    elif progress["pages_read"] > 0:
        reply = f"You've read {progress['pages_read']} pages of {book.title}."
    else:
        reply = f"You haven't logged any reading for {book.title} yet."
    
    # Build UI
    ui_data = ui_builder.build_book_progress_card(
        book=book,
        pages_read=progress["pages_read"],
        total_pages=progress["total_pages"],
        progress_percent=progress["progress_percent"]
    )
    
    return ChatResponse(
        reply=reply,
        action_taken="SHOW_BOOK_PROGRESS",
        ui=UIInstruction(**ui_data)
    )


async def handle_show_monthly_summary(db, user_uuid, intent):
    """Handle SHOW_MONTHLY_SUMMARY intent."""
    summary = await reading_service.get_monthly_summary(
        db=db,
        user_id=user_uuid,
        month=intent.month,
        year=intent.year
    )
    
    # Build reply text
    month_names = ["", "January", "February", "March", "April", "May", "June",
                   "July", "August", "September", "October", "November", "December"]
    month_name = month_names[summary["month"]]
    
    if summary["books_read"] == 0:
        reply = f"You haven't logged any reading in {month_name} {summary['year']} yet."
        return ChatResponse(
            reply=reply,
            action_taken="SHOW_MONTHLY_SUMMARY",
            ui=None
        )
    
    reply = f"In {month_name} {summary['year']}, you read {summary['total_pages']} pages across {summary['books_read']} book(s). 🎉"
    
    # Build UI
    ui_data = ui_builder.build_reading_summary_card(
        month=summary["month"],
        year=summary["year"],
        books_read=summary["books_read"],
        total_pages=summary["total_pages"],
        books=summary["books"]
    )
    
    return ChatResponse(
        reply=reply,
        action_taken="SHOW_MONTHLY_SUMMARY",
        ui=UIInstruction(**ui_data)
    )


async def handle_list_recent_reads(db, user_uuid, intent):
    """Handle LIST_RECENT_READS intent."""
    sessions = await reading_service.get_recent_reads(
        db=db,
        user_id=user_uuid,
        limit=intent.limit or 10
    )
    
    if not sessions:
        return ChatResponse(
            reply="You haven't logged any reading sessions yet. Try saying 'I read 30 pages of [book name]'.",
            action_taken="LIST_RECENT_READS",
            ui=None
        )
    
    reply = f"Here are your {len(sessions)} most recent reading sessions:"
    
    # Build UI
    ui_data = ui_builder.build_reading_list_card(sessions)
    
    return ChatResponse(
        reply=reply,
        action_taken="LIST_RECENT_READS",
        ui=UIInstruction(**ui_data)
    )
