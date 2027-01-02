import asyncio
import json
import logging
from collections.abc import AsyncIterator
from contextlib import suppress

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import ValidationError

from app.chat import ui
from app.chat.chat_service import SendFn, process_message
from app.chat.suggestions import Chip, Suggestions
from app.core.dependencies import (
    authenticate,
    get_current_user,
    get_reading_service,
    get_user_repository,
    security,
)
from app.core.exceptions import (
    AuthenticationError,
    DemoLimitError,
    DomainException,
    UsageLimitError,
)
from app.core.usage_limits import charge_request
from app.database import async_engine
from app.schemas.chat import ChatRequest
from app.schemas.models import User
from app.services.reading_service import ReadingService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat", tags=["chat"])


@router.get("/suggestions")
async def opening_suggestions(
    user: User = Depends(get_current_user),
    reading_service: ReadingService = Depends(get_reading_service),
) -> list[Chip]:
    suggest = await Suggestions.for_reader(user.id, reading_service)
    return suggest.opening()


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

        user = await _authenticate(auth_data["token"])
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

            await _take_turn(request, user, websocket.send_json)

    except WebSocketDisconnect:
        logger.info(
            "WebSocket disconnected: %s", user.email if user else "unauthenticated"
        )
    except Exception:
        logger.exception("WebSocket error")
        with suppress(Exception):
            await websocket.close(code=1011, reason="Internal error")


@router.post("/message")
async def post_message(
    request: ChatRequest,
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> StreamingResponse:
    user = await _authenticate(credentials.credentials)
    if not user:
        raise AuthenticationError("Invalid or expired token.")
    return StreamingResponse(
        _stream_turn(request, user),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


async def _stream_turn(request: ChatRequest, user: User) -> AsyncIterator[str]:
    frames: asyncio.Queue[dict | None] = asyncio.Queue()
    turn = asyncio.create_task(_take_turn(request, user, frames.put))
    turn.add_done_callback(lambda _: frames.put_nowait(None))
    try:
        while frame := await frames.get():
            yield f"data: {json.dumps(frame)}\n\n"
    finally:
        turn.cancel()


async def _take_turn(request: ChatRequest, user: User, send: SendFn) -> None:
    try:
        await charge_request(user)
        async with async_engine.begin() as conn:
            reply = await process_message(request, user, conn, send)
        await send({"type": "done", **reply})
    except WebSocketDisconnect:
        raise
    except DemoLimitError as e:
        await send(ui.error_frame(e.message, "default", [ui.SIGN_UP]))
    except UsageLimitError as e:
        await send(ui.error_frame(e.message, "default"))
    except Exception:
        logger.exception("Chat turn failed")
        await send(ui.error_frame("Something went wrong processing your message."))


async def _authenticate(token: str) -> User | None:
    async with async_engine.begin() as conn:
        try:
            return await authenticate(token, get_user_repository(conn))
        except DomainException:
            return None
