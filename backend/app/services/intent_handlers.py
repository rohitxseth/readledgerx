import uuid
from sqlalchemy.ext.asyncio import AsyncConnection
from app.schemas.intents import ChatResponse, UIInstruction, ParsedIntent
from app.services import book_service, reading_service, ui_builder, conversation_service


async def handle_add_reading(
    conn: AsyncConnection, user_uuid: uuid.UUID, intent: ParsedIntent
) -> ChatResponse:
    """Log reading session. Book is resolved/created if needed."""
    book = await book_service.resolve_book(conn, intent.book_title)
    await reading_service.add_reading(
        conn=conn,
        user_id=user_uuid,
        book_id=book["id"],
        pages=intent.pages,
        read_on=intent.date,
    )
    return ChatResponse(
        reply=f"Added {intent.pages} pages to {book['title']}. Keep it up! 📚",
        action_taken="ADD_READING",
        ui=None,
    )


async def handle_show_book_progress(
    conn: AsyncConnection, user_uuid: uuid.UUID, intent: ParsedIntent
) -> ChatResponse:
    """Show progress on a specific book with ownership enforced."""
    book = await book_service.resolve_book(conn, intent.book_title)
    progress = await reading_service.get_book_progress(
        conn=conn, user_id=user_uuid, book_id=book["id"]
    )

    book_data = progress["book"]
    if not book_data:
        return ChatResponse(
            reply=f"Couldn't find the book {intent.book_title}.",
            action_taken="SHOW_BOOK_PROGRESS",
            ui=None,
        )

    if progress["progress_percent"] is not None:
        reply = f"You're {progress['progress_percent']}% through {book_data['title']} ({progress['pages_read']} of {progress['total_pages']} pages)."
    elif progress["pages_read"] > 0:
        reply = f"You've read {progress['pages_read']} pages of {book_data['title']}."
    else:
        reply = f"You haven't logged any reading for {book_data['title']} yet."

    ui_data = ui_builder.build_book_progress_card(
        book=book_data,
        pages_read=progress["pages_read"],
        total_pages=progress["total_pages"],
        progress_percent=progress["progress_percent"],
    )

    return ChatResponse(
        reply=reply, action_taken="SHOW_BOOK_PROGRESS", ui=UIInstruction(**ui_data)
    )


async def handle_conversation_intent(
    conn: AsyncConnection, user_uuid: uuid.UUID, message: str
) -> ChatResponse:
    """Handle conversational queries (no database access needed)."""
    user_message = message or "Hello"

    try:
        reply = await conversation_service.handle_conversation(user_message, user_uuid)
    except Exception:
        reply = "Hi there! I'm Ria, your reading companion. I'd love to help you track your reading progress. You can tell me what you've read, ask about your progress on any book, or see your reading summaries!"

    return ChatResponse(reply=reply, action_taken="CONVERSATION", ui=None)


INTENT_HANDLERS = {
    "ADD_READING": handle_add_reading,
    "SHOW_BOOK_PROGRESS": handle_show_book_progress,
}
