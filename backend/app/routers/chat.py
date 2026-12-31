import logging
from contextlib import suppress

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from app.chat import ui
from app.chat.chat_service import process_message
from app.core.dependencies import authenticate, get_user_repository
from app.core.exceptions import DomainException, UsageLimitError
from app.core.usage_limits import charge_request
from app.database import async_engine
from app.schemas.chat import ChatRequest
from app.schemas.models import User

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat")


@router.websocket("/ws")
async def ws_chat(websocket: WebSocket):
    await websocket.accept()
    user = None

    try:
        auth_data = await websocket.receive_json()
        if auth_data.get("type") != "auth" or not auth_data.get("token"):
            await websocket.send_json(
                ui.error_frame("Auth required. Send: {type: 'auth', token: '<JWT>'}.")
            )
            await websocket.close(code=4001, reason="Auth required")
            return

        user = await _authenticate_ws(auth_data["token"])
        if not user:
            await websocket.send_json(ui.error_frame("Invalid or expired token."))
            await websocket.close(code=4003, reason="Auth failed")
            return

        await websocket.send_json(
            {"type": "auth_ok", "user_id": str(user.id), "email": user.email}
        )
        logger.info("WebSocket connected: %s", user.email)

        while True:
            data = await websocket.receive_json()
            msg_type = data.get("type", "")

            if msg_type == "ping":
                await websocket.send_json({"type": "pong"})
                continue

            if msg_type != "message":
                await websocket.send_json(
                    ui.error_frame(f"Unknown message type: {msg_type}")
                )
                continue

            try:
                request = ChatRequest.model_validate(data)
            except ValidationError as e:
                await websocket.send_json(
                    ui.error_frame(f"Invalid message format: {e}")
                )
                continue

            try:
                await charge_request(user.id)
                async with async_engine.begin() as conn:
                    await process_message(request, user, conn, websocket.send_json)
            except WebSocketDisconnect:
                raise
            except UsageLimitError as e:
                await websocket.send_json(ui.error_frame(e.message))
            except Exception:
                logger.exception("Chat turn failed")
                await websocket.send_json(
                    ui.error_frame("Something went wrong processing your message.")
                )

    except WebSocketDisconnect:
        logger.info(
            "WebSocket disconnected: %s", user.email if user else "unauthenticated"
        )
    except Exception:
        logger.exception("WebSocket error")
        with suppress(Exception):
            await websocket.close(code=1011, reason="Internal error")


async def _authenticate_ws(token: str) -> User | None:
    async with async_engine.begin() as conn:
        try:
            return await authenticate(token, get_user_repository(conn))
        except DomainException:
            return None
