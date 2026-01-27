from sqlalchemy.ext.asyncio import AsyncConnection
from app.domain import Intent, IntentType, User
from app.services.conversation_response_selector import ConversationResponseSelector
from app.services.book_resolution_service import BookService
from app.services.reading_management_service import ReadingService
from datetime import datetime


class MessageHandler:
    def __init__(self, conn: AsyncConnection):
        self.conn = conn
        self.conversation_selector = ConversationResponseSelector()
        self.book_service = BookService(conn)
        self.reading_service = ReadingService(conn)

    async def handle(self, intent: Intent, user: User) -> dict:
        if intent.type == IntentType.CONVERSATION:
            return await self._handle_conversation(intent)
        elif intent.type == IntentType.ADD_READING:
            return await self._handle_add_reading(intent, user)
        elif intent.type == IntentType.SHOW_BOOK_PROGRESS:
            return await self._handle_show_progress(intent, user)
        else:
            return {
                "message": "I'm not sure what you're asking. Try: 'I read 50 pages of Harry Potter'",
                "ui_component": None,
            }

    async def _handle_conversation(self, intent: Intent) -> dict:
        response = self.conversation_selector.select_response(intent)
        return {"message": response, "ui_component": None}

    async def _handle_add_reading(self, intent: Intent, user: User) -> dict:
        book_title = intent.entities.get("book_title")
        pages = intent.entities.get("pages")
        date_str = intent.entities.get("date")

        if not book_title or not pages:
            return {
                "message": "I couldn't understand which book and how many pages. Try: 'I read 50 pages of Harry Potter'",
                "ui_component": None,
            }

        book = await self.book_service.resolve_book(book_title)
        if not book:
            return {
                "message": f"I couldn't find a book matching '{book_title}'. Please try a different title.",
                "ui_component": None,
            }

        session_date = datetime.fromisoformat(date_str) if date_str else None
        await self.reading_service.add_reading_session(
            user.id, book.id, pages, session_date
        )

        progress = await self.reading_service.get_book_progress(user.id, book.id)

        return {
            "message": f"Great! Logged {pages} pages of '{book.title}'.",
            "ui_component": {
                "type": "book_progress",
                "data": progress.to_dict() if progress else None,
            },
        }

    async def _handle_show_progress(self, intent: Intent, user: User) -> dict:
        book_title = intent.entities.get("book_title")

        if not book_title:
            all_progress = await self.reading_service.get_all_progress(user.id)
            if not all_progress:
                return {
                    "message": "You haven't tracked any reading yet!",
                    "ui_component": None,
                }

            return {
                "message": "Here's your reading progress:",
                "ui_component": {
                    "type": "reading_list",
                    "data": [p.to_dict() for p in all_progress],
                },
            }

        book = await self.book_service.resolve_book(book_title)
        if not book:
            return {
                "message": f"I couldn't find a book matching '{book_title}'.",
                "ui_component": None,
            }

        progress = await self.reading_service.get_book_progress(user.id, book.id)
        if not progress:
            return {
                "message": f"You haven't started reading '{book.title}' yet.",
                "ui_component": None,
            }

        return {
            "message": f"Your progress on '{book.title}':",
            "ui_component": {
                "type": "book_progress",
                "data": progress.to_dict(),
            },
        }
