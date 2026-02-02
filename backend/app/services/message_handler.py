from sqlalchemy.ext.asyncio import AsyncConnection
from app.domain import Intent, IntentType, User
from app.services.conversation_response_selector import ConversationResponseSelector
from app.services.book_resolution_service import BookService
from app.services.reading_management_service import ReadingService
from app.integrations.google_books import GoogleBooksClient
from datetime import datetime
import logging

logger = logging.getLogger(__name__)


class MessageHandler:
    def __init__(self, conn: AsyncConnection):
        self.conn = conn
        self.conversation_selector = ConversationResponseSelector()
        self.book_service = BookService(conn)
        self.reading_service = ReadingService(conn)
        self.google_books_client = GoogleBooksClient()

    async def handle(self, intent: Intent, user: User) -> dict:
        logger.info(f"Handling intent: {intent.type.value}")

        handlers = {
            IntentType.CONVERSATION: self._handle_conversation,
            IntentType.START_TRACKING: self._handle_start_tracking,
            IntentType.MODIFY_PROGRESS: self._handle_modify_progress,
            IntentType.SHOW_PROGRESS: self._handle_show_progress,
            IntentType.SHOW_BOOK: self._handle_show_book,
        }

        handler = handlers.get(intent.type)
        if handler:
            if intent.type == IntentType.CONVERSATION:
                return await handler(intent)
            return await handler(intent, user)

        return self._handle_unknown(intent)

    async def _handle_conversation(self, intent: Intent) -> dict:
        category = intent.conversation_category
        logger.info(f"Conversation category: {category.value if category else 'other'}")
        response = self.conversation_selector.select_response(intent)
        return {"message": response, "ui_component": None}

    async def _handle_start_tracking(self, intent: Intent, user: User) -> dict:
        book_title = intent.entities.get("book_title")

        if not book_title:
            logger.warning("Missing book title in START_TRACKING intent")
            return {
                "message": "Which book would you like to start tracking? Try: 'Track Atomic Habits'",
                "ui_component": None,
            }

        logger.info(f"Starting to track book: '{book_title}'")
        book = await self.book_service.resolve_book(book_title)
        if not book:
            logger.warning(f"Book not found: '{book_title}'")
            return {
                "message": f"I couldn't find a book matching '{book_title}'. Please try a different title.",
                "ui_component": None,
            }

        # Check if user already has progress on this book
        existing_progress = await self.reading_service.get_book_progress(
            user.id, book.id
        )

        if existing_progress:
            logger.info(f"User already tracking '{book.title}'")
            return {
                "message": f"You're already tracking '{book.title}'! You've read {existing_progress.pages_read} of {existing_progress.total_pages} pages ({existing_progress.progress_percentage}%).",
                "ui_component": {
                    "type": "book_progress",
                    "data": existing_progress.to_dict(),
                },
            }

        # Add initial reading session with 0 pages to start tracking
        await self.reading_service.add_reading_session(user.id, book.id, 0, None)
        logger.info(f"Started tracking '{book.title}' successfully")

        # Get the progress to show
        progress = await self.reading_service.get_book_progress(user.id, book.id)

        return {
            "message": f"Great! I've added '{book.title}' to your reading list. Start logging your pages whenever you're ready!",
            "ui_component": {
                "type": "book_progress",
                "data": progress.to_dict() if progress else None,
            },
        }

    async def _handle_modify_progress(self, intent: Intent, user: User) -> dict:
        book_title = intent.entities.get("book_title")
        action = intent.entities.get("action", "add")  # add, set, reduce, remove
        pages = intent.entities.get("pages")
        percentage = intent.entities.get("percentage")
        date_str = intent.entities.get("date")

        if not book_title:
            logger.warning("Missing book title in intent entities")
            return {
                "message": "I couldn't understand which book. Try: 'I read 50 pages of Harry Potter' or 'Remove Harry Potter from tracking'",
                "ui_component": None,
            }

        logger.info(f"Modifying progress: action={action}, book='{book_title}'")
        book = await self.book_service.resolve_book(book_title)
        if not book:
            logger.warning(f"Book not found: '{book_title}'")
            return {
                "message": f"I couldn't find a book matching '{book_title}'. Please try a different title.",
                "ui_component": None,
            }

        # Handle remove action
        if action == "remove":
            await self.reading_service.remove_book_tracking(user.id, book.id)
            logger.info(f"Removed tracking for '{book.title}'")
            return {
                "message": f"I've removed '{book.title}' from your tracking list.",
                "ui_component": None,
            }

        # Validate pages or percentage is provided for other actions
        if not pages and not percentage:
            logger.warning("Missing pages or percentage in intent entities")
            return {
                "message": "I couldn't understand the amount. Try: 'I read 50 pages' or 'I'm at 25%'",
                "ui_component": None,
            }

        # Calculate pages from percentage if needed
        if percentage is not None and not pages:
            total_pages = book.page_count or 0
            if total_pages == 0:
                return {
                    "message": f"I don't have the total page count for '{book.title}', so I can't calculate percentage. Please use page numbers instead.",
                    "ui_component": None,
                }
            pages = int((percentage / 100) * total_pages)
            logger.info(
                f"Converted {percentage}% to {pages} pages (total: {total_pages})"
            )

        session_date = self._parse_date(date_str) if date_str else None

        # Handle different actions
        try:
            if action == "add":
                await self.reading_service.add_reading_session(
                    user.id, book.id, pages, session_date
                )
                message = f"Great! Logged {pages} pages of '{book.title}'."
            elif action == "reduce":
                result = await self.reading_service.reduce_reading_progress(
                    user.id, book.id, pages, session_date
                )
                pages_reduced = result.get("pages_reduced", pages)
                message = f"Updated! Reduced progress by {pages_reduced} pages for '{book.title}'."
            elif action == "set":
                await self.reading_service.set_reading_progress(
                    user.id, book.id, pages, session_date
                )
                message = (
                    f"Updated! Set your progress to {pages} pages for '{book.title}'."
                )
            else:
                return {
                    "message": f"I don't understand the action '{action}'. Try: 'I read 50 pages' or 'Remove this book'",
                    "ui_component": None,
                }
        except ValueError as e:
            logger.warning(f"Error modifying progress: {e}")
            return {
                "message": f"I couldn't update your progress: {str(e)}",
                "ui_component": None,
            }

        logger.info(
            f"Progress modified successfully: {action} {pages} pages of '{book.title}'"
        )
        progress = await self.reading_service.get_book_progress(user.id, book.id)

        return {
            "message": message,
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
        filter_type = intent.entities.get("filter")

        if not book_title:
            return await self._handle_show_all_progress(user, filter_type)

        return await self._handle_show_book_progress(book_title, user)

    async def _handle_show_all_progress(
        self, user: User, filter_type: str = None
    ) -> dict:
        logger.info(f"Fetching reading progress with filter: {filter_type}")
        all_progress = await self.reading_service.get_all_progress(user.id)

        if not all_progress:
            logger.info("No reading history found")
            return {
                "message": "You haven't tracked any reading yet!",
                "ui_component": None,
            }

        # Apply filter
        if filter_type == "completed":
            filtered = [p for p in all_progress if p.progress_percentage >= 100]
            message_prefix = "Here are the books you've completed:"
            empty_message = "You haven't completed any books yet. Keep reading!"
        elif filter_type == "in_progress":
            filtered = [p for p in all_progress if 0 < p.progress_percentage < 100]
            message_prefix = "Here are the books you're currently reading:"
            empty_message = "You don't have any books in progress."
        elif filter_type == "not_started":
            filtered = [p for p in all_progress if p.progress_percentage == 0]
            message_prefix = "Here are the books you've tracked but not started:"
            empty_message = "All your tracked books have some progress!"
        else:
            filtered = all_progress
            message_prefix = "Here's your reading progress:"
            empty_message = None

        if not filtered and empty_message:
            return {
                "message": empty_message,
                "ui_component": None,
            }

        logger.info(
            f"Retrieved progress for {len(filtered)} books (filter: {filter_type})"
        )
        return {
            "message": message_prefix,
            "ui_component": {
                "type": "reading_list",
                "data": [p.to_dict() for p in filtered],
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
                "message": "I can understand simple commands like 'hi', 'help', 'bye', etc. For complex queries, please configure the LLM.",
                "ui_component": None,
            }

        return {
            "message": "I'm not sure what you're asking. Could you please rephrase? or type 'help' for assistance.",
            "ui_component": None,
        }

    async def _handle_show_book(self, intent: Intent, user: User) -> dict:
        """Handle book search and preview without adding to library."""
        query = intent.entities.get("query")
        search_by = intent.entities.get("search_by")

        if not query:
            logger.warning("Missing query in SHOW_BOOK intent")
            return {
                "message": "What book would you like to see? Try: 'atomic habits' or 'books by ayn rand'",
                "ui_component": None,
            }

        logger.info(f"Searching for books: query='{query}', search_by={search_by}")

        # Search for books using Google Books API
        books = await self.google_books_client.search_books(query, search_by)

        if not books:
            logger.warning(f"No books found for query: '{query}'")
            return {
                "message": f"I couldn't find any books matching '{query}'. Try a different search term.",
                "ui_component": None,
            }

        logger.info(f"Found {len(books)} books for query: '{query}'")

        # Determine the message based on search type
        if search_by == "author":
            message = f"Here are books by {query}:"
        elif len(books) == 1:
            message = f"Here's what I found for '{query}':"
        else:
            message = f"Here are books matching '{query}':"

        return {
            "message": message,
            "ui_component": {
                "type": "book_preview",
                "data": [book.to_dict() for book in books],
            },
        }
