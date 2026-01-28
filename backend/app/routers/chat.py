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
    logger.debug(
        f"[DEBUG-TEMP] Request entry - user_id={current_user.id}, message_len={len(request.message)}"
    )
    logger.info(f"Message received from user {current_user.email}: '{request.message}'")

    user_repo = UserRepository(conn)
    chat_history = await user_repo.get_chat_history(current_user.id)
    logger.info(f"Retrieved {len(chat_history)} messages from chat history")

    intent_service = IntentService()
    intent = await intent_service.parse_intent(request.message, chat_history)

    message_handler = MessageHandler(conn)
    result = await message_handler.handle(intent, current_user)

    timestamp = datetime.utcnow().isoformat()
    new_messages = [
        {"role": "user", "content": request.message, "timestamp": timestamp},
        {"role": "assistant", "content": result["message"], "timestamp": timestamp},
    ]
    await user_repo.update_chat_history(current_user.id, new_messages)
    logger.info("Chat history updated with new exchange")

    logger.info(
        f"Response sent: '{result['message'][:50]}...'"
        if len(result["message"]) > 50
        else f"Response sent: '{result['message']}'"
    )

    return ChatResponse(reply=result["message"], ui=result.get("ui_component"))
