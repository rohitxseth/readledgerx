import logging
from datetime import datetime
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncConnection

from app.core import get_db_connection, get_current_user
from app.schemas.intents import ChatRequest, ChatResponse
from app.services.intent_service import IntentService
from app.services.message_handler import MessageHandler
from app.repositories.user_repository import UserRepository
from app.domain import User

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("/message", response_model=ChatResponse)
async def process_message(
    request: ChatRequest,
    current_user: User = Depends(get_current_user),
    conn: AsyncConnection = Depends(get_db_connection),
):
    # TEMP DEBUG: Log incoming request details
    logger.debug(f"📨 === NEW CHAT REQUEST ===")
    logger.debug(f"User ID: {current_user.id}")
    logger.debug(f"User Email: {current_user.email}")
    logger.debug(f"Message Length: {len(request.message)} chars")
    logger.info(f"Message received from user {current_user.email}: '{request.message}'")

    # TEMP DEBUG: Log database connection
    logger.debug(f"Database connection established: {conn is not None}")

    user_repo = UserRepository(conn)
    logger.debug("UserRepository instantiated")

    chat_history = await user_repo.get_chat_history(current_user.id)
    # TEMP DEBUG: Log chat history details
    logger.debug(f"Chat history entries: {len(chat_history)}")
    if chat_history:
        logger.debug(
            f"Last message in history: {chat_history[-1].get('role', 'unknown')}"
        )
    logger.info(f"Retrieved {len(chat_history)} messages from chat history")

    # TEMP DEBUG: Intent parsing phase
    logger.debug("🔍 Starting intent parsing...")
    intent_service = IntentService()
    logger.debug("IntentService instantiated")

    intent = await intent_service.parse_intent(request.message, chat_history)
    # TEMP DEBUG: Log parsed intent details
    logger.debug(f"Parsed Intent Type: {intent.type.value}")
    logger.debug(f"Intent Confidence: {intent.confidence:.3f}")
    logger.debug(f"Intent Entities: {intent.entities}")
    if hasattr(intent, "conversation_category") and intent.conversation_category:
        logger.debug(f"Conversation Category: {intent.conversation_category.value}")

    # TEMP DEBUG: Message handling phase
    logger.debug("⚙️ Starting message handling...")
    message_handler = MessageHandler(conn)
    logger.debug("MessageHandler instantiated")

    result = await message_handler.handle(intent, current_user)
    # TEMP DEBUG: Log handler result
    logger.debug(f"Handler Result Keys: {list(result.keys())}")
    logger.debug(f"Response Message Length: {len(result.get('message', ''))} chars")
    logger.debug(f"UI Component Present: {result.get('ui_component') is not None}")

    # TEMP DEBUG: Chat history update phase
    logger.debug("💾 Updating chat history...")
    timestamp = datetime.utcnow().isoformat()
    logger.debug(f"Timestamp: {timestamp}")

    new_messages = [
        {"role": "user", "content": request.message, "timestamp": timestamp},
        {"role": "assistant", "content": result["message"], "timestamp": timestamp},
    ]
    logger.debug(f"New messages to save: {len(new_messages)}")

    await user_repo.update_chat_history(current_user.id, new_messages)
    logger.info("Chat history updated with new exchange")
    logger.debug("✓ Chat history update complete")

    logger.info(
        f"Response sent: '{result['message'][:50]}...'"
        if len(result["message"]) > 50
        else f"Response sent: '{result['message']}'"
    )
    logger.debug(f"📤 === CHAT REQUEST COMPLETE ===")

    return ChatResponse(reply=result["message"], ui=result.get("ui_component"))
