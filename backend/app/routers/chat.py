import logging
import uuid
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncConnection

from app.database import get_db
from app.schemas.intents import ChatRequest, ChatResponse
from app.services.intent_parser import parse_intent, IntentParseError
from app.services.intent_handlers import INTENT_HANDLERS, handle_conversation_intent
from app.routers.auth import get_current_user

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("/message", response_model=ChatResponse)
async def process_message(
    request: ChatRequest,
    current_user: dict = Depends(get_current_user),
    conn: AsyncConnection = Depends(get_db),
):
    """Process chat message with intent routing. Stateless, ownership enforced."""
    user_uuid = current_user["id"]

    try:
        intent = await parse_intent(request.message, request.context)
    except IntentParseError as e:
        return ChatResponse(reply=str(e), action_taken=None, ui=None)

    if intent.intent == "CONVERSATION":
        return await handle_conversation_intent(conn, user_uuid, request.message)

    handler = INTENT_HANDLERS.get(intent.intent)
    if handler:
        try:
            return await handler(conn, user_uuid, intent)
        except Exception as e:
            logger.error(f"Error handling intent {intent.intent}: {str(e)}")
            raise HTTPException(status_code=500, detail="Internal server error")

    return ChatResponse(
        reply="Sorry, I couldn't understand your request. Try telling me what you read or ask about your book progress!",
        action_taken=None,
        ui=None,
    )
