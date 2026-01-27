import logging
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncConnection

from app.core import get_db_connection, get_current_user
from app.schemas.intents import ChatRequest, ChatResponse
from app.services.intent_service import IntentService
from app.services.message_handler import MessageHandler
from app.domain import User

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("/message", response_model=ChatResponse)
async def process_message(
    request: ChatRequest,
    current_user: User = Depends(get_current_user),
    conn: AsyncConnection = Depends(get_db_connection),
):
    intent_service = IntentService()
    intent = await intent_service.parse_intent(request.message)

    message_handler = MessageHandler(conn)
    result = await message_handler.handle(intent, current_user)

    return ChatResponse(
        reply=result["message"],
        ui=result.get("ui_component"),
    )
