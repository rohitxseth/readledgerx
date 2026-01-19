import uuid
import logging
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import User
from app.schemas.intents import ChatRequest, ChatResponse, UIInstruction
from app.services.intent_parser import parse_intent, IntentParseError
from app.services import book_service, reading_service, ui_builder, conversation_service
from app.routers.auth import get_current_user

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/chat",
    tags=["chat"],
)


@router.post("/message", response_model=ChatResponse)
async def process_message(
    request: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Process a chat message from an authenticated user.

    IMPORTANT: user_id is derived from JWT token via get_current_user dependency.
    Clients must NEVER send user_id explicitly - it's extracted from the Authorization header.
    All queries are scoped by current_user.id to enforce ownership.
    """
    user_uuid = current_user.id
    logger.info(
        f"Processing chat message from user {user_uuid}: {request.message[:100]}"
    )

    try:
        # Step 1-3: Parse intent using LLM
        try:
            intent = await parse_intent(request.message, request.context)
            logger.info(f"Parsed intent: {intent.intent} for user {user_uuid}")
        except IntentParseError as e:
            logger.warning(f"Intent parse error for user {user_uuid}: {str(e)}")
            return ChatResponse(reply=str(e), action_taken=None, ui=None)

        # Step 4-6: Route and execute based on intent type
        if intent.intent == "ADD_READING":
            logger.info(f"Handling ADD_READING intent for user {user_uuid}")
            return await handle_add_reading(db, user_uuid, intent)

        elif intent.intent == "SHOW_BOOK_PROGRESS":
            logger.info(f"Handling SHOW_BOOK_PROGRESS intent for user {user_uuid}")
            return await handle_show_book_progress(db, user_uuid, intent)

        elif intent.intent == "SHOW_MONTHLY_SUMMARY":
            logger.info(f"Handling SHOW_MONTHLY_SUMMARY intent for user {user_uuid}")
            return await handle_show_monthly_summary(db, user_uuid, intent)

        elif intent.intent == "LIST_RECENT_READS":
            logger.info(f"Handling LIST_RECENT_READS intent for user {user_uuid}")
            return await handle_list_recent_reads(db, user_uuid, intent)

        elif intent.intent == "CONVERSATION":
            logger.info(f"Handling CONVERSATION intent for user {user_uuid}")
            return await handle_conversation(db, user_uuid, request.message)

        else:
            logger.warning(f"Unknown intent type: {intent.intent} for user {user_uuid}")
            return ChatResponse(
                reply="Sorry, I couldn't understand your request. Try telling me what you read or ask about your book progress, or let me know if you need help with your reading activity!",
                action_taken=None,
                ui=None,
            )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(
            f"Error processing message for user {user_uuid}: {str(e)}", exc_info=True
        )
        raise HTTPException(status_code=500, detail="Internal server error")
    except Exception as e:
        logger.error(
            f"Error processing message for user {user_uuid}: {str(e)}", exc_info=True
        )
        raise HTTPException(status_code=500, detail="Internal server error")


async def handle_add_reading(db, user_uuid, intent):
    """Handle ADD_READING intent."""
    logger.info(f"Resolving book: {intent.book_title} for user {user_uuid}")
    # Resolve book
    book = await book_service.resolve_book(db, intent.book_title)
    logger.info(f"Book resolved: {book.title} (ID: {book.id})")

    # Add reading session
    session = await reading_service.add_reading(
        db=db,
        user_id=user_uuid,
        book_id=book.id,
        pages=intent.pages,
        read_on=intent.date,
    )
    logger.info(
        f"Reading session added: {session.id} - {intent.pages} pages of {book.title} on {intent.date}"
    )

    return ChatResponse(
        reply=f"Added {intent.pages} pages to {book.title}. Keep it up! 📚",
        action_taken="ADD_READING",
        ui=None,  # No UI for add reading, just confirmation
    )


async def handle_show_book_progress(db, user_uuid, intent):
    """Handle SHOW_BOOK_PROGRESS intent."""
    logger.info(f"Fetching book progress for: {intent.book_title} (user: {user_uuid})")
    # Resolve book
    book = await book_service.resolve_book(db, intent.book_title)

    # Get progress
    progress = await reading_service.get_book_progress(
        db=db, user_id=user_uuid, book_id=book.id
    )

    logger.info(
        f"Book progress retrieved: {progress['pages_read']} pages read, {progress['progress_percent']}% complete"
    )

    # Build reply text
    if progress["progress_percent"] is not None:
        reply = f"You're {progress['progress_percent']}% through {book.title} ({progress['pages_read']} of {progress['total_pages']} pages)."
    elif progress["pages_read"] > 0:
        reply = f"You've read {progress['pages_read']} pages of {book.title}."
    else:
        logger.warning(f"No reading logged for book {book.title} (user: {user_uuid})")
        reply = f"You haven't logged any reading for {book.title} yet."

    # Build UI
    ui_data = ui_builder.build_book_progress_card(
        book=book,
        pages_read=progress["pages_read"],
        total_pages=progress["total_pages"],
        progress_percent=progress["progress_percent"],
    )

    return ChatResponse(
        reply=reply, action_taken="SHOW_BOOK_PROGRESS", ui=UIInstruction(**ui_data)
    )


async def handle_show_monthly_summary(db, user_uuid, intent):
    """Handle SHOW_MONTHLY_SUMMARY intent."""
    logger.info(
        f"Fetching monthly summary for user {user_uuid} - Month: {intent.month}, Year: {intent.year}"
    )
    summary = await reading_service.get_monthly_summary(
        db=db, user_id=user_uuid, month=intent.month, year=intent.year
    )

    # Build reply text
    month_names = [
        "",
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    ]
    month_name = month_names[summary["month"]]

    if summary["books_read"] == 0:
        logger.warning(
            f"No reading found for {month_name} {summary['year']} (user: {user_uuid})"
        )
        reply = f"You haven't logged any reading in {month_name} {summary['year']} yet."
        return ChatResponse(reply=reply, action_taken="SHOW_MONTHLY_SUMMARY", ui=None)

    logger.info(
        f"Monthly summary: {summary['books_read']} books, {summary['total_pages']} pages in {month_name} {summary['year']}"
    )
    reply = f"In {month_name} {summary['year']}, you read {summary['total_pages']} pages across {summary['books_read']} book(s). 🎉"

    # Build UI
    ui_data = ui_builder.build_reading_summary_card(
        month=summary["month"],
        year=summary["year"],
        books_read=summary["books_read"],
        total_pages=summary["total_pages"],
        books=summary["books"],
    )

    return ChatResponse(
        reply=reply, action_taken="SHOW_MONTHLY_SUMMARY", ui=UIInstruction(**ui_data)
    )


async def handle_list_recent_reads(db, user_uuid, intent):
    """Handle LIST_RECENT_READS intent."""
    limit = intent.limit or 10
    logger.info(f"Fetching recent reads for user {user_uuid} (limit: {limit})")
    sessions = await reading_service.get_recent_reads(
        db=db, user_id=user_uuid, limit=limit
    )

    if not sessions:
        logger.warning(f"No reading sessions found for user {user_uuid}")
        return ChatResponse(
            reply="You haven't logged any reading sessions yet. Try saying 'I read 30 pages of [book name]'.",
            action_taken="LIST_RECENT_READS",
            ui=None,
        )

    logger.info(
        f"Retrieved {len(sessions)} recent reading sessions for user {user_uuid}"
    )
    reply = f"Here are your {len(sessions)} most recent reading sessions:"

    # Build UI
    ui_data = ui_builder.build_reading_list_card(sessions)

    return ChatResponse(
        reply=reply, action_taken="LIST_RECENT_READS", ui=UIInstruction(**ui_data)
    )


async def handle_conversation(db, user_uuid, message):
    """Handle CONVERSATION intent."""
    logger.info(f"Handling CONVERSATION intent for user {user_uuid}: {message}")

    user_message = message or "Hello"

    try:
        reply = await conversation_service.handle_conversation(user_message, user_uuid)
    except Exception as e:
        logger.error(
            f"Error in general chat service for user {user_uuid}: {str(e)}",
            exc_info=True,
        )

        reply = "Hi there! I'm Ria, your reading companion. I'd love to help you track your reading progress. You can tell me what you've read, ask about your progress on any book, or see your reading summaries!"

    return ChatResponse(reply=reply, action_taken="CONVERSATION", ui=None)
