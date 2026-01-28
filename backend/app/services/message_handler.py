from sqlalchemy.ext.asyncio import AsyncConnection
from app.domain import Intent, IntentType, User
from app.services.conversation_response_selector import ConversationResponseSelector
from app.services.book_resolution_service import BookService
from app.services.reading_management_service import ReadingService
from datetime import datetime
import logging

logger = logging.getLogger(__name__)


class MessageHandler:
    def __init__(self, conn: AsyncConnection):
        self.conn = conn
        self.conversation_selector = ConversationResponseSelector()
        self.book_service = BookService(conn)
        self.reading_service = ReadingService(conn)

    async def handle(self, intent: Intent, user: User) -> dict:
        # TEMP DEBUG: Log message handler entry
        logger.debug(f"🎯 MessageHandler.handle called")
        logger.debug(f"Intent type: {intent.type.value}")
        logger.debug(f"Intent confidence: {intent.confidence:.3f}")
        logger.debug(f"User ID: {user.id}")
        logger.info(f"Handling intent: {intent.type.value}")

        handlers = {
            IntentType.CONVERSATION: self._handle_conversation,
            IntentType.ADD_READING: self._handle_add_reading,
            IntentType.SHOW_BOOK_PROGRESS: self._handle_show_progress,
        }
        logger.debug(f"Available handlers: {list(handlers.keys())}")

        handler = handlers.get(intent.type)
        logger.debug(f"Handler found: {handler is not None}")

        if handler:
            logger.debug(f"Executing handler for {intent.type.value}...")
            if intent.type == IntentType.CONVERSATION:
                logger.debug("Calling conversation handler (no user required)")
                result = await handler(intent)
            else:
                logger.debug(f"Calling handler with user context")
                result = await handler(intent, user)
            logger.debug(f"Handler completed, result keys: {list(result.keys())}")
            return result

        logger.debug("⚠️ No handler found, using unknown handler")
        return self._handle_unknown(intent)

    async def _handle_conversation(self, intent: Intent) -> dict:
        category = intent.conversation_category
        logger.info(f"Conversation category: {category.value if category else 'other'}")
        response = self.conversation_selector.select_response(intent)
        return {"message": response, "ui_component": None}

    async def _handle_add_reading(self, intent: Intent, user: User) -> dict:
        # TEMP DEBUG: Log add reading handler entry
        logger.debug("📖 _handle_add_reading called")
        logger.debug(f"Intent entities: {intent.entities}")

        book_title = intent.entities.get("book_title")
        pages = intent.entities.get("pages")
        date_str = intent.entities.get("date")

        logger.debug(
            f"Extracted - book_title: '{book_title}', pages: {pages}, date: '{date_str}'"
        )

        if not book_title or not pages:
            logger.warning("Missing book title or pages in intent entities")
            logger.debug("❌ Validation failed: missing required entities")
            return {
                "message": "I couldn't understand which book and how many pages. Try: 'I read 50 pages of Harry Potter'",
                "ui_component": None,
            }

        logger.info(f"Adding reading: {pages} pages of '{book_title}'")
        logger.debug("Resolving book...")
        book = await self.book_service.resolve_book(book_title)

        if not book:
            logger.warning(f"Book not found: '{book_title}'")
            logger.debug("❌ Book resolution failed")
            return {
                "message": f"I couldn't find a book matching '{book_title}'. Please try a different title.",
                "ui_component": None,
            }

        logger.debug(f"✓ Book resolved: ID={book.id}, Title='{book.title}'")

        logger.debug(f"Parsing date: '{date_str}'")
        session_date = self._parse_date(date_str) if date_str else None
        logger.debug(f"Session date: {session_date}")

        logger.debug(f"Adding reading session to database...")
        await self.reading_service.add_reading_session(
            user.id, book.id, pages, session_date
        )
        logger.info(f"Reading logged successfully: {pages} pages of '{book.title}'")
        logger.debug("✓ Reading session added")

        logger.debug("Fetching book progress...")
        progress = await self.reading_service.get_book_progress(user.id, book.id)
        logger.debug(f"Progress retrieved: {progress is not None}")

        return {
            "message": f"Great! Logged {pages} pages of '{book.title}'.",
            "ui_component": {
                "type": "book_progress",
                "data": progress.to_dict() if progress else None,
            },
        }

    def _parse_date(self, date_str: str) -> datetime:
        """Parse natural language dates ('today', 'yesterday') or ISO format dates."""
        date_str_lower = date_str.lower().strip()

        if date_str_lower == "today":
            return datetime.now()
        elif date_str_lower == "yesterday":
            from datetime import timedelta

            return datetime.now() - timedelta(days=1)
        else:
            try:
                return datetime.fromisoformat(date_str)
            except ValueError:
                logger.warning(
                    f"Could not parse date: '{date_str}', using current date"
                )
                return datetime.now()

    async def _handle_show_progress(self, intent: Intent, user: User) -> dict:
        book_title = intent.entities.get("book_title")

        if not book_title:
            return await self._handle_show_all_progress(user)

        return await self._handle_show_book_progress(book_title, user)

    async def _handle_show_all_progress(self, user: User) -> dict:
        logger.info("Fetching all reading progress")
        all_progress = await self.reading_service.get_all_progress(user.id)

        if not all_progress:
            logger.info("No reading history found")
            return {
                "message": "You haven't tracked any reading yet!",
                "ui_component": None,
            }

        logger.info(f"Retrieved progress for {len(all_progress)} books")
        return {
            "message": "Here's your reading progress:",
            "ui_component": {
                "type": "reading_list",
                "data": [p.to_dict() for p in all_progress],
            },
        }

    async def _handle_show_book_progress(self, book_title: str, user: User) -> dict:
        logger.info(f"Fetching progress for: '{book_title}'")
        book = await self.book_service.resolve_book(book_title)

        if not book:
            logger.warning(f"Book not found: '{book_title}'")
            return {
                "message": f"I couldn't find a book matching '{book_title}'.",
                "ui_component": None,
            }

        progress = await self.reading_service.get_book_progress(user.id, book.id)
        if not progress:
            logger.info(f"No progress found for book: '{book.title}'")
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

    def _handle_unknown(self, intent: Intent) -> dict:
        logger.warning(f"Unknown intent type: {intent.type.value}")

        if intent.entities.get("error") == "LLM parser not available":
            return {
                "message": "I can understand simple commands like 'hi', 'help', 'bye', etc. For complex queries, please configure the OpenAI API key.",
                "ui_component": None,
            }

        return {
            "message": "I'm not sure what you're asking. Try: 'I read 50 pages of Harry Potter' or 'Show my progress'",
            "ui_component": None,
        }
