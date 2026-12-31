from collections.abc import Awaitable, Callable

from sqlalchemy.ext.asyncio import AsyncConnection

from app.chat import ui
from app.chat.router_agent import RouterAgent
from app.chat.session_manager import (
    add_message,
    create_session,
    get_conversation_history,
    load_session,
    save_metadata,
)
from app.core.dependencies import get_llm, get_reading_service
from app.schemas.chat import ChatRequest
from app.schemas.models import User

SendFn = Callable[[dict], Awaitable[None]]


async def process_message(
    request: ChatRequest, user: User, conn: AsyncConnection, send_fn: SendFn
) -> dict:
    session = await _resolve_session(conn, request, user)
    session_id = session["id"]
    metadata = session["metadata"] or {}

    click = request.action_data
    said = f"[Action: {click.action}]" if click else request.message
    history = await get_conversation_history(conn, session_id)
    await add_message(conn, session_id, "user", said)

    async def stream_callback(element: dict) -> None:
        if element["type"] in ("text_chunk", "text_restart"):
            await send_fn({"session_id": str(session_id), **element})
        else:
            await send_fn(
                {"type": "element", "session_id": str(session_id), "element": element}
            )

    context = {
        "conn": conn,
        "user": user,
        "metadata": dict(metadata),
        "reading": await get_reading_service(conn).get_all_progress(user.id),
        "last_log": _last_log(history),
    }
    agent = RouterAgent(get_llm(), context, stream_callback)
    result = await agent.run(request, history)

    if context["metadata"] != metadata:
        await save_metadata(conn, session_id, context["metadata"])

    message_id = await add_message(
        conn,
        session_id,
        "assistant",
        ui.spoken(result["response"]["elements"])[:1000],
        ui_payload=result["response"],
        tool_calls=agent.calls or None,
    )

    reply = {"session_id": str(session_id), "message_id": message_id, **result}
    await send_fn({"type": "done", **reply})
    return reply


async def _resolve_session(
    conn: AsyncConnection, request: ChatRequest, user: User
) -> dict:
    if request.session_id:
        session = await load_session(conn, request.session_id)
        if session and session["user_id"] == user.id:
            return session
    return await create_session(conn, user.id)


def _last_log(history: list[dict]) -> dict:
    calls = [call for message in history for call in message.get("tool_calls") or []]
    logs = [call["args"] for call in calls if call["name"] == "log_reading"]
    return logs[-1] if logs else {}
