import asyncio
import json
import logging
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

from app.chat import ui
from app.chat.prompt import SYSTEM_PROMPT
from app.chat.tools import TOOL_DEFINITIONS, TOOL_STATUS, execute_tool

logger = logging.getLogger(__name__)

_LLM_MAX_RETRIES = 2
_LLM_RETRY_DELAY_S = 1.0
_MAX_LLM_CALLS = 3
_MAX_HISTORY_TURNS = 20
_MAX_LISTED_BOOKS = 20

_DEFAULT_SUGGESTIONS = ["Show my progress", "What should I read next?", "Help"]
_ERROR_SUGGESTIONS = ["Try again", "Help"]

_HELP_PHRASES = frozenset({"help", "help me", "what can you do", "commands", "options"})

_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "").lstrip("0") or "0" for n in _NUMBER.findall(text)}


def _first_line(text: str) -> str:
    return text.strip().partition("\n")[0]


def _cards(elements: list[dict]) -> list[dict]:
    latest = {}
    for position, element in enumerate(elements):
        if element["type"] in ("text", "action_buttons"):
            continue
        key = element.get("data", {}).get("book_id", position)
        latest.pop(key, None)
        latest[key] = element
    return list(latest.values())


def _result(
    elements: list[dict], suggestions: list[str], session_updates: dict | None = None
) -> dict:
    return {
        "response": ui.composite(elements),
        "session_updates": session_updates or {},
        "suggestions": suggestions,
    }


class RouterAgent:
    def __init__(
        self,
        llm: BaseChatModel | None,
        metadata: dict,
        context: dict,
        stream_callback: Callable[[dict], Awaitable[None]] | None = None,
    ):
        self.llm = llm
        self.metadata = metadata
        self.context = context
        self.stream_callback = stream_callback

    async def run(self, user_input: dict, history: list[dict]) -> dict:
        intercepted = self._intercept(user_input)
        if intercepted is not None:
            return intercepted

        if self.llm is None:
            return self._error_result(
                "AI service is not configured. Please set up Azure OpenAI or OpenAI credentials."
            )

        messages = self._build_messages(history, user_input)
        results = []
        reply = ""
        llm_calls = _MAX_LLM_CALLS
        if user_input.get("message_type") == "action_click":
            click = self._as_tool_call(user_input.get("action_data") or {})
            results = await self._run_tools(click, user_input, messages)
            llm_calls = 1
        for calls_left in reversed(range(llm_calls)):
            response = await self._call_llm(
                messages, may_use_tools=calls_left > 0, stream=not results
            )
            if response is None:
                break
            if not response.tool_calls:
                reply = _first_line(response.content)
                break
            results += await self._run_tools(response, user_input, messages)

        if results:
            return self._answer(reply, results, messages)
        if reply:
            return _result([ui.text(reply)], _DEFAULT_SUGGESTIONS)
        return self._error_result(
            "I'm having trouble processing your request. Please try again."
        )

    async def _call_llm(
        self, messages: list[BaseMessage], may_use_tools: bool, stream: bool
    ) -> AIMessageChunk | None:
        choice = {} if may_use_tools else {"tool_choice": "none"}
        llm_with_tools = self.llm.bind_tools(TOOL_DEFINITIONS, **choice)
        for attempt in range(1, _LLM_MAX_RETRIES + 1):
            response = None
            streamed = ""
            try:
                async for chunk in llm_with_tools.astream(messages):
                    response = chunk if response is None else response + chunk
                    text = _first_line(response.content)
                    if stream and self.stream_callback and text != streamed:
                        await self.stream_callback(
                            {
                                "type": "text_chunk",
                                "content": text.removeprefix(streamed),
                                "style": "default",
                            }
                        )
                        streamed = text
                return response
            except Exception:
                # Once text has reached the client, a retry would stream it twice.
                if streamed or attempt == _LLM_MAX_RETRIES:
                    logger.exception("LLM call failed")
                    return None
                logger.warning(
                    "LLM call failed (attempt %d); retrying", attempt, exc_info=True
                )
                await asyncio.sleep(_LLM_RETRY_DELAY_S * attempt)
        return None

    def _intercept(self, user_input: dict) -> dict | None:
        """Answer requests whose reply is fixed without calling the LLM."""
        message = (user_input.get("message") or "").strip().lower().rstrip("?!.")
        if message in _HELP_PHRASES:
            return _result([ui.help_card()], _DEFAULT_SUGGESTIONS)
        return None

    @staticmethod
    def _as_tool_call(click: dict) -> AIMessage:
        call = {
            "name": click.get("action") or "",
            "args": click.get("payload") or {},
            "id": "click",
        }
        return AIMessage(content="", tool_calls=[call])

    async def _run_tools(
        self, response: AIMessage, user_input: dict, messages: list[BaseMessage]
    ) -> list[dict]:
        already_run = [
            (call["name"], call["args"])
            for message in messages
            if isinstance(message, AIMessage)
            for call in message.tool_calls
        ]
        messages.append(response)

        results = []
        for call in response.tool_calls:
            if (call["name"], call["args"]) in already_run:
                outcome = "Already done."
            else:
                result = await self._run_tool(call["name"], call["args"], user_input)
                results.append(result)
                shown = ui.on_screen(result["elements"]) or "nothing"
                outcome = f"{ui.spoken(result['elements'])}\nOn screen: {shown}"
            messages.append(ToolMessage(content=outcome, tool_call_id=call["id"]))
        return results

    async def _run_tool(self, name: str, args: dict, user_input: dict) -> dict:
        if user_input.get("message_type") == "action_click":
            args = {**args, "action_data": user_input.get("action_data") or {}}

        await self._stream(ui.progress(TOOL_STATUS.get(name, "One moment…")))
        result = await execute_tool(name, args, self.context)
        self.metadata.update(result["metadata_updates"])
        for card in _cards(result["elements"]):
            await self._stream(card)
        return result

    async def _stream(self, element: dict) -> None:
        if self.stream_callback:
            await self.stream_callback(element)

    def _answer(
        self, reply: str, results: list[dict], messages: list[BaseMessage]
    ) -> dict:
        elements = [element for result in results for element in result["elements"]]
        fixed_text = [element for element in elements if element["type"] == "text"]
        buttons = [
            element
            for element in results[-1]["elements"]
            if element["type"] == "action_buttons"
        ]
        known = _numbers(" ".join(str(message.content) for message in messages))
        if reply and _numbers(reply) <= known:
            answer = [*_cards(elements), ui.text(reply)]
        else:
            if reply:
                logger.warning("Reply quoted a number that isn't in the data")
            answer = [*fixed_text, *_cards(elements)]

        remembered = any(result["metadata_updates"] for result in results)
        return _result(
            [*answer, *buttons],
            results[-1]["suggestions"],
            {"metadata": self.metadata} if remembered else None,
        )

    def _build_messages(
        self, history: list[dict], user_input: dict
    ) -> list[BaseMessage]:
        messages = [SystemMessage(content=f"{SYSTEM_PROMPT}{self._situation()}")]
        for msg in history[-_MAX_HISTORY_TURNS:]:
            content = msg.get("content") or ""
            if msg.get("role") == "user":
                messages.append(HumanMessage(content=content))
            elif msg.get("role") == "assistant":
                shown = ui.on_screen((msg.get("ui_payload") or {}).get("elements", []))
                if shown:
                    messages.append(SystemMessage(content=f"On screen:\n{shown}"))
                messages.append(AIMessage(content=content))

        current = self._format_user_input(user_input)
        if current:
            messages.append(HumanMessage(content=current))
        return messages

    def _situation(self) -> str:
        today = datetime.now(UTC)
        lines = [f"Today is {today:%A} {today.day} {today:%B %Y} ({today:%Y-%m-%d})."]

        reading = self.context.get("reading") or []
        if reading:
            lines.append("Their books, most recently read first:")
            lines += [
                f"- {ui.describe_book(book.model_dump(mode='json'))}"
                for book in reading[:_MAX_LISTED_BOOKS]
            ]
        else:
            lines.append(
                "They aren't tracking any books yet. If they don't name one, ask which."
            )
        if len(reading) > _MAX_LISTED_BOOKS:
            lines.append(f"- and {len(reading) - _MAX_LISTED_BOOKS} more")
        return "\n".join(lines)

    @staticmethod
    def _format_user_input(user_input: dict) -> str:
        message = user_input.get("message") or ""
        if user_input.get("message_type") != "action_click":
            return message

        action_data = user_input.get("action_data") or {}
        parts = [f"[Action: {action_data.get('action', '')}]"]
        payload = action_data.get("payload", {})
        if payload:
            parts.append(f"Payload: {json.dumps(payload)}")
        if message:
            parts.append(message)
        return " ".join(parts)

    @staticmethod
    def _error_result(message: str) -> dict:
        return _result([ui.text(message, style="error")], _ERROR_SUGGESTIONS)
