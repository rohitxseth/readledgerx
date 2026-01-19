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


async def handle_show_monthly_summary(
    conn: AsyncConnection, user_uuid: uuid.UUID, intent: ParsedIntent
) -> ChatResponse:
    """Aggregate monthly reading stats with ownership enforced."""
    summary = await reading_service.get_monthly_summary(
        conn=conn, user_id=user_uuid, month=intent.month, year=intent.year
    )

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
        reply = f"You haven't logged any reading in {month_name} {summary['year']} yet."
        return ChatResponse(reply=reply, action_taken="SHOW_MONTHLY_SUMMARY", ui=None)

    reply = f"In {month_name} {summary['year']}, you read {summary['total_pages']} pages across {summary['books_read']} book(s). 🎉"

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


async def handle_list_recent_reads(
    conn: AsyncConnection, user_uuid: uuid.UUID, intent: ParsedIntent
) -> ChatResponse:
    """List recent reading sessions with ownership enforced."""
    limit = intent.limit or 10
    sessions = await reading_service.get_recent_reads(
        conn=conn, user_id=user_uuid, limit=limit
    )

    if not sessions:
        return ChatResponse(
            reply="You haven't logged any reading sessions yet. Try saying 'I read 30 pages of [book name]'.",
            action_taken="LIST_RECENT_READS",
            ui=None,
        )

    reply = f"Here are your {len(sessions)} most recent reading sessions:"
    ui_data = ui_builder.build_reading_list_card(sessions)

    return ChatResponse(
        reply=reply, action_taken="LIST_RECENT_READS", ui=UIInstruction(**ui_data)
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


async def handle_get_book_recommendation(
    conn: AsyncConnection, user_uuid: uuid.UUID, intent: ParsedIntent
) -> ChatResponse:
    """Placeholder for book recommendations (out of scope for Core migration)."""
    genre_text = f" in the {intent.genre} genre" if intent.genre else ""

    reply = (
        f"I'd love to help with book recommendations{genre_text}! "
        "While I don't have a recommendation engine yet, I can show you your reading history "
        "to help you rediscover what you loved. Try asking 'What did I read this month?' "
        "to see your recent favorites!"
    )

    return ChatResponse(
        reply=reply,
        action_taken="GET_BOOK_RECOMMENDATION",
        ui=None,
    )


async def handle_set_reading_goal(
    conn: AsyncConnection, user_uuid: uuid.UUID, intent: ParsedIntent
) -> ChatResponse:
    """Placeholder for setting reading goals (out of scope for Core migration)."""
    goal_type = intent.goal_type or "daily"
    pages = intent.pages

    reply = (
        f"Great ambition! I've noted that you want to read {pages} pages {goal_type}. "
        f"While goal tracking isn't fully implemented yet, I'll help you stay on track by "
        f"celebrating every page you log. Keep reading! 📚"
    )

    return ChatResponse(
        reply=reply,
        action_taken="SET_READING_GOAL",
        ui=None,
    )


async def handle_get_reading_goal(
    conn: AsyncConnection, user_uuid: uuid.UUID, intent: ParsedIntent
) -> ChatResponse:
    """Placeholder for retrieving reading goals (out of scope for Core migration)."""
    reply = (
        "Reading goal tracking is coming soon! For now, I can help you see your progress "
        "by showing your monthly summaries or recent reading sessions. "
        "Try asking 'What did I read this month?' to see how you're doing!"
    )

    return ChatResponse(
        reply=reply,
        action_taken="GET_READING_GOAL",
        ui=None,
    )


INTENT_HANDLERS = {
    "ADD_READING": handle_add_reading,
    "SHOW_BOOK_PROGRESS": handle_show_book_progress,
    "SHOW_MONTHLY_SUMMARY": handle_show_monthly_summary,
    "LIST_RECENT_READS": handle_list_recent_reads,
    "GET_BOOK_RECOMMENDATION": handle_get_book_recommendation,
    "SET_READING_GOAL": handle_set_reading_goal,
    "GET_READING_GOAL": handle_get_reading_goal,
}
