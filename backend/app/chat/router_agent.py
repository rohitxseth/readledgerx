"""
Router Agent — single LLM-powered agent that handles all chat interactions.

The agent:
  1. Converses with the user naturally to identify intent and collect entities
  2. Calls the appropriate workflow tool once all required data is gathered
  3. Handles greetings, help, and irrelevant questions gracefully

All tool definitions are auto-discovered from ``app.chat.tools``.
"""

import asyncio
import json
import logging
from typing import Awaitable, Callable, Optional

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.chat.prompt import SYSTEM_PROMPT
from app.chat.tools import TOOL_DEFINITIONS, execute_tool
from app.chat import ui
from app.config.llm_config import get_langchain_llm

logger = logging.getLogger(__name__)

# Default suggestions when no tool provides them
_DEFAULT_SUGGESTIONS = [
    "Search for a book",
    "Show my progress",
    "Help",
]

# Contextual suggestion mapping by tool name
_TOOL_SUGGESTIONS = {
    "search_books": ["Track a book", "Search another", "Show my progress"],
    "start_tracking": ["Log pages", "Show progress", "Search books"],
    "log_reading": ["Log more pages", "Show progress", "Search books"],
    "show_progress": ["Log pages", "Search books", "Help"],
}


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

_LLM_MAX_RETRIES = 2
_LLM_RETRY_DELAY_S = 1.0


async def run(
    session: dict,
    user_input: dict,
    history: list[dict],
    context: dict,
    stream_callback: Optional[Callable[[dict], Awaitable[None]]] = None,
) -> dict:
    """Run one agent turn.

    Args:
        session:         Session dict (id, user_id, metadata).
        user_input:      Current turn's user_input dict.
        history:         Conversation history (oldest first).
        context:         Execution context (conn, user, etc.) passed to tools.
        stream_callback: Optional async callable to stream BDUI elements live.

    Returns:
        dict with ``response``, ``session_updates``, ``suggestions``.
    """
    session_id = session.get("id", "")
    metadata = _parse_metadata(session.get("metadata"))

    logger.info("agent.run: session=%s", session_id)

    messages = build_messages(history, user_input)

    llm = get_langchain_llm()
    if llm is None:
        return _error_result(
            "AI service is not configured. Please set up Azure OpenAI or OpenAI credentials."
        )

    last_exc = None
    for attempt in range(1, _LLM_MAX_RETRIES + 1):
        try:
            llm_with_tools = llm.bind_tools(TOOL_DEFINITIONS)

            # Stream LLM response, accumulating chunks
            full_response = None
            async for chunk in llm_with_tools.astream(messages):
                if full_response is None:
                    full_response = chunk
                else:
                    full_response = full_response + chunk

                # Forward text tokens to the client immediately
                if chunk.content and stream_callback:
                    await stream_callback(
                        {
                            "type": "text_chunk",
                            "content": chunk.content,
                            "style": "default",
                        }
                    )

            # --- Tool calls detected ---
            if full_response and full_response.tool_calls:
                logger.info(
                    "agent.run: LLM requested %d tool call(s): %s",
                    len(full_response.tool_calls),
                    [tc["name"] for tc in full_response.tool_calls],
                )
                return await _handle_tool_calls(
                    tool_calls=full_response.tool_calls,
                    context=context,
                    session=session,
                    metadata=metadata,
                    stream_callback=stream_callback,
                    user_input=user_input,
                    llm_text=full_response.content or "",
                )

            # --- Plain text response ---
            text_content = (full_response.content or "") if full_response else ""
            logger.info("agent.run: text response (%d chars)", len(text_content))
            return {
                "response": ui.composite([ui.text(text_content)]),
                "session_updates": {},
                "suggestions": _infer_suggestions_from_text(text_content),
            }

        except Exception as exc:
            last_exc = exc
            if attempt < _LLM_MAX_RETRIES:
                logger.warning(
                    "agent.run: LLM call failed (attempt %d/%d): %s",
                    attempt,
                    _LLM_MAX_RETRIES,
                    exc,
                )
                await asyncio.sleep(_LLM_RETRY_DELAY_S * attempt)
            else:
                logger.error(
                    "agent.run: LLM call failed after %d attempts: %s",
                    _LLM_MAX_RETRIES,
                    exc,
                    exc_info=True,
                )

    return _error_result(
        "I'm having trouble processing your request. Please try again."
    )


# ---------------------------------------------------------------------------
# Tool-call handler
# ---------------------------------------------------------------------------


async def _handle_tool_calls(
    tool_calls: list[dict],
    context: dict,
    session: dict,
    metadata: dict,
    stream_callback: Optional[Callable[[dict], Awaitable[None]]] = None,
    user_input: dict | None = None,
    llm_text: str = "",
) -> dict:
    """Execute tool calls returned by the LLM and assemble the response."""
    all_elements: list[dict] = []
    
    if llm_text:
        all_elements.append(ui.text(llm_text))
        
    session_updates: dict = {}
    suggestions: list[str] = []

    # Action data to inject into tool args for action_click messages
    _action_data: dict = {}
    if user_input and user_input.get("message_type") == "action_click":
        _action_data = user_input.get("action_data") or {}

    for tc in tool_calls:
        tool_name = tc["name"]
        tool_args = tc["args"]

        # Inject action_data into tool args so tools can handle action_click
        if _action_data:
            tool_args = {**tool_args, "action_data": _action_data}

        # Notify the client that work is happening
        if stream_callback:
            await stream_callback(
                ui.progress(f"Running {tool_name.replace('_', ' ')}…")
            )

        try:
            logger.info("tool execution started [%s] args=%s", tool_name, tool_args)
            result = await execute_tool(tool_name, tool_args, context)
        except Exception as exc:
            logger.error(
                "tool execution failed [%s]: %s", tool_name, exc, exc_info=True
            )
            result = {
                "elements": [
                    ui.text(f"Sorry, that operation failed: {exc}", style="error")
                ],
                "suggestions": ["Try again", "Help"],
                "metadata_updates": {},
            }

        elements = result.get("elements", [])
        meta_updates = result.get("metadata_updates", {})
        tool_suggestions = result.get("suggestions", [])

        all_elements.extend(elements)
        if meta_updates:
            session_updates["metadata"] = json.dumps({**metadata, **meta_updates})
        if tool_suggestions:
            suggestions = tool_suggestions

        # Stream each element to the client
        if stream_callback:
            for el in elements:
                await stream_callback(el)

    # Build contextual suggestions from the tools that were called
    if not suggestions:
        tool_names = [tc["name"] for tc in tool_calls]
        suggestions = _suggestions_for_tools(tool_names)

    return {
        "response": (
            ui.composite(all_elements) if all_elements else ui.text_response("Done.")
        ),
        "session_updates": session_updates,
        "suggestions": suggestions,
    }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _suggestions_for_tools(tool_names: list[str]) -> list[str]:
    """Build contextual suggestions based on which tools were called."""
    seen = set()
    suggestions = []
    for name in tool_names:
        for s in _TOOL_SUGGESTIONS.get(name, []):
            if s not in seen:
                seen.add(s)
                suggestions.append(s)
    return suggestions[:4] if suggestions else _DEFAULT_SUGGESTIONS


def _infer_suggestions_from_text(text_content: str) -> list[str]:
    """Infer contextual suggestions from a plain-text LLM response."""
    lower = text_content.lower()

    if any(w in lower for w in ["book", "read", "track", "search"]):
        return ["Search books", "Show my progress", "Help"]
    if any(w in lower for w in ["hello", "hi", "hey", "help", "what can"]):
        return ["Search for a book", "Show my progress", "Help"]

    return _DEFAULT_SUGGESTIONS


def _parse_metadata(raw) -> dict:
    """Safely parse session metadata which may be a JSON string or dict."""
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return {}
    return {}


def _error_result(message: str) -> dict:
    """Build a standardised error result dict."""
    return {
        "response": ui.error_response(message),
        "session_updates": {},
        "suggestions": ["Try again", "Help"],
    }


# ---------------------------------------------------------------------------
# Message building (converts DB history + user input → LangChain messages)
# ---------------------------------------------------------------------------

_MAX_HISTORY_TURNS = 20


def build_messages(history: list[dict], user_input: dict) -> list:
    """Convert DB history + current user input into LangChain messages.

    Assistant messages are enriched with a summary of any tool-produced BDUI
    elements (from ``ui_payload``) so the LLM retains multi-turn workflow context.
    """
    messages = [SystemMessage(content=SYSTEM_PROMPT)]

    # Replay recent history
    for msg in history[-_MAX_HISTORY_TURNS:]:
        role = msg.get("role", "")
        content = msg.get("content", "") or ""
        if role == "user":
            messages.append(HumanMessage(content=content))
        elif role == "assistant":
            enriched = _enrich_assistant_content(content, msg.get("ui_payload"))
            messages.append(AIMessage(content=enriched))

    # Current user message
    current_text = _format_user_input(user_input)
    if current_text:
        messages.append(HumanMessage(content=current_text))

    return messages


def _enrich_assistant_content(text: str, ui_payload) -> str:
    """Append a concise summary of BDUI elements so the LLM keeps tool context."""
    if not ui_payload:
        return text
    payload = ui_payload if isinstance(ui_payload, dict) else {}
    elements = payload.get("elements", [])
    if not elements:
        return text

    parts = [text] if text else []
    parts.extend(ui.summarize_elements(elements, include_text=False))
    return " | ".join(parts) if parts else text


def _format_user_input(user_input: dict) -> str:
    """Format the current user input into a readable string for the LLM."""
    message_type = user_input.get("message_type", "text")
    message = user_input.get("message", "") or ""

    if message_type == "action_click":
        action_data = user_input.get("action_data") or {}
        action = action_data.get("action", "")
        payload = action_data.get("payload", {})
        parts = [f"[Action: {action}]"]
        if payload:
            parts.append(f"Payload: {json.dumps(payload)}")
        if message:
            parts.append(message)
        return " ".join(parts)

    return message
