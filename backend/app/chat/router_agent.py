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
from app.chat.tools import (
    LOOKUPS,
    TOOL_DEFINITIONS,
    TOOL_STATUS,
    TryAgain,
    execute_tool,
)

logger = logging.getLogger(__name__)

_LLM_MAX_RETRIES = 2
_LLM_RETRY_DELAY_S = 1.0
_MAX_LLM_CALLS = 3
_MAX_HISTORY_TURNS = 20
_MAX_LISTED_BOOKS = 20
_TYPING_DELAY_S = 0.02

_DEFAULT_SUGGESTIONS = ["Show my progress", "What should I read next?", "Help"]
_ERROR_SUGGESTIONS = ["Try again", "Help"]

_HELP_PHRASES = frozenset({"help", "help me", "what can you do", "commands", "options"})
_SEARCH_PHRASES = frozenset(
    {"search books", "search for a book", "search for another book"}
)

_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_QUOTE_OR_TITLE = re.compile(r'[“"][^”"]*(?:[”"]|$)|\*(?=\S)[^*]*(?:\*|$)')


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "").lstrip("0") or "0" for n in _NUMBER.findall(text)}


def _claims(text: str) -> str:
    return _QUOTE_OR_TITLE.sub(lambda name: " " * len(name[0]), text)


def _first_line(text: str) -> str:
    return text.strip().partition("\n")[0]


def _replay(calls: list[dict], turn: int) -> list[BaseMessage]:
    if not calls:
        return []
    calls = [{**call, "id": f"{turn}.{i}"} for i, call in enumerate(calls)]
    made = [{key: call[key] for key in ("name", "args", "id")} for call in calls]
    return [
        AIMessage(content="", tool_calls=made),
        *(ToolMessage(call["outcome"], tool_call_id=call["id"]) for call in calls),
    ]


def _cards(elements: list[dict]) -> list[dict]:
    latest = {}
    for position, element in enumerate(elements):
        if element["type"] == "text":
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
        self.calls: list[dict] = []
        self._known: set[str] = set()
        self._in_view: set[str] = set()

    async def run(self, user_input: dict, history: list[dict]) -> dict:
        intercepted = self._intercept(user_input)
        if intercepted is not None:
            return intercepted

        if self.llm is None:
            return self._error_result(
                "AI service is not configured. Please set up Azure OpenAI or OpenAI credentials."
            )

        messages = self._build_messages(history, user_input)
        self._known = _numbers(" ".join(str(message.content) for message in messages))
        if history:
            last_reply = history[-1].get("ui_payload") or {}
            self._in_view = ui.books_on(last_reply.get("elements", []))
        results = []
        reply = ""
        llm_calls = _MAX_LLM_CALLS
        if user_input.get("message_type") == "action_click":
            click = self._as_tool_call(user_input.get("action_data") or {})
            results = await self._run_tools(click, user_input, messages, alone=False)
            llm_calls = 1
        for calls_left in reversed(range(llm_calls)):
            response = await self._call_llm(messages, may_use_tools=calls_left > 0)
            if response is None:
                break
            if response.tool_calls:
                if response.content:
                    await self._stream({"type": "text_restart"})
                alone = not results and len(response.tool_calls) == 1
                results += await self._run_tools(response, user_input, messages, alone)
                if results and results[0]["complete"]:
                    reply = ui.spoken(results[0]["elements"])
                    break
                continue

            reply = _first_line(response.content)
            unknown = self._unknown(reply)
            if not unknown:
                break
            logger.warning("Reply quoted a number that isn't in the data")
            advice = (
                f"{', '.join(sorted(unknown))} isn't in the data. "
                "Reply again without it, or look it up."
            )
            messages += [response, SystemMessage(content=advice)]
            reply = ""
            await self._stream({"type": "text_restart"})

        if results:
            return self._answer(reply, results)
        if reply:
            return _result([ui.text(reply)], _DEFAULT_SUGGESTIONS)
        return self._error_result(
            "I'm having trouble processing your request. Please try again."
        )

    async def _call_llm(
        self, messages: list[BaseMessage], may_use_tools: bool
    ) -> AIMessageChunk | None:
        choice = {} if may_use_tools else {"tool_choice": "none"}
        llm_with_tools = self.llm.bind_tools(TOOL_DEFINITIONS, **choice)
        for attempt in range(1, _LLM_MAX_RETRIES + 1):
            response = None
            typed = ""
            try:
                async for chunk in llm_with_tools.astream(messages):
                    response = chunk if response is None else response + chunk
                    text = _first_line(response.content)
                    typed += await self._type(self._checked(text)[len(typed) :])
                if response and not self._unknown(text):
                    await self._type(text[len(typed) :])
                return response
            except Exception:
                # Once text has reached the client, a retry would stream it twice.
                if typed or attempt == _LLM_MAX_RETRIES:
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
        if message in _SEARCH_PHRASES:
            question = "What are you looking for? A title, an author or a topic works."
            return _result([ui.text(question)], ui.SEARCH_EXAMPLES)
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
        self,
        response: AIMessage,
        user_input: dict,
        messages: list[BaseMessage],
        alone: bool,
    ) -> list[dict]:
        already_run = [(call["name"], call["args"]) for call in self.calls]
        messages.append(response)

        results = []
        for call in response.tool_calls:
            name, args = call["name"], call["args"]
            if (name, args) in already_run:
                outcome = "Already done."
            else:
                try:
                    result = await self._run_tool(name, args, user_input)
                except TryAgain as advice:
                    outcome = str(advice)
                else:
                    await self._show(name, result, alone)
                    results.append(result)
                    shown = ui.on_screen(result["elements"]) or "nothing"
                    where = result["hidden"] or "On screen"
                    outcome = f"{ui.spoken(result['elements'])}\n{where}: {shown}"
                self.calls.append({"name": name, "args": args, "outcome": outcome})
            messages.append(ToolMessage(content=outcome, tool_call_id=call["id"]))
        return results

    async def _run_tool(self, name: str, args: dict, user_input: dict) -> dict:
        if user_input.get("message_type") == "action_click":
            args = {**args, "action_data": user_input.get("action_data") or {}}

        await self._stream(ui.progress(TOOL_STATUS.get(name, "One moment…")))
        result = await execute_tool(name, args, self.context)
        self.metadata.update(result["metadata_updates"])
        return result

    async def _show(self, name: str, result: dict, alone: bool) -> None:
        text = ui.spoken(result["elements"])
        shown = ui.on_screen(result["elements"])
        self._known |= _numbers(shown if result["suggests"] else f"{text} {shown}")

        books = ui.books_on(result["elements"])
        if result["in_words"]:
            result["hidden"] = "Not on screen"
        elif name in LOOKUPS and books and books <= self._in_view:
            result["hidden"] = "Still on screen"
        else:
            result["hidden"] = None

        result["complete"] = alone and result["suggests"] and not self._unknown(text)
        if result["complete"] and self.stream_callback:
            for word in re.findall(r"\S+\s*", text):
                await self._type(word)
                await asyncio.sleep(_TYPING_DELAY_S)
        if not result["hidden"]:
            for card in _cards(result["elements"]):
                await self._stream(card)

    def _unknown(self, text: str) -> set[str]:
        return _numbers(_claims(text)) - self._known

    def _checked(self, text: str) -> str:
        for number in _NUMBER.finditer(_claims(text)):
            if number.end() == len(text) or self._unknown(number[0]):
                return text[: number.start()]
        return text

    async def _type(self, content: str) -> str:
        if not content or not self.stream_callback:
            return ""
        await self.stream_callback({"type": "text_chunk", "content": content})
        return content

    async def _stream(self, element: dict) -> None:
        if self.stream_callback:
            await self.stream_callback(element)

    def _answer(self, reply: str, results: list[dict]) -> dict:
        if reply:
            seen = [result for result in results if not result["hidden"]]
            cards = _cards([el for result in seen for el in result["elements"]])
            said = [ui.text(reply)]
            answer = said + cards if results[0]["complete"] else cards + said
        else:
            elements = [element for result in results for element in result["elements"]]
            fixed_text = [element for element in elements if element["type"] == "text"]
            answer = [*fixed_text, *_cards(elements)]

        remembered = any(result["metadata_updates"] for result in results)
        return _result(
            answer,
            results[-1]["suggestions"],
            {"metadata": self.metadata} if remembered else None,
        )

    def _build_messages(
        self, history: list[dict], user_input: dict
    ) -> list[BaseMessage]:
        messages = [
            SystemMessage(content=SYSTEM_PROMPT),
            SystemMessage(content=self._situation()),
        ]
        for turn, msg in enumerate(history[-_MAX_HISTORY_TURNS:]):
            content = msg.get("content") or ""
            if msg.get("role") == "user":
                messages.append(HumanMessage(content=content))
            elif msg.get("role") == "assistant":
                messages += _replay(msg.get("tool_calls") or [], turn)
                messages.append(AIMessage(content=content))

        current = self._format_user_input(user_input)
        if current:
            messages.append(HumanMessage(content=current))
        return messages

    def _situation(self) -> str:
        today = datetime.now(UTC)
        lines = [
            "Right now, with everything they have told you so far already saved:",
            f"Today is {today:%A} {today.day} {today:%B %Y} ({today:%Y-%m-%d}).",
        ]

        reading = self.context.get("reading") or []
        if reading:
            lines.append(ui.describe_library(reading))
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
