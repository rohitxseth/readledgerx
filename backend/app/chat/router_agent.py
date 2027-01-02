import asyncio
import logging
import re
import unicodedata
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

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
from app.chat.prompt import (
    LANGUAGE_REMINDER,
    LATIN_LETTERS,
    SYSTEM_PROMPT,
    TAP_REMINDER,
)
from app.chat.suggestions import AFTER_ERROR, Chip, blend, ready_made
from app.chat.tools import (
    LOOKUPS,
    TOOL_DEFINITIONS,
    TOOL_STATUS,
    TryAgain,
    as_meant,
    execute_tool,
    last_log_after,
    with_days_ago,
)
from app.schemas.chat import ChatActionData, ChatRequest

logger = logging.getLogger(__name__)

_LLM_MAX_RETRIES = 2
_LLM_RETRY_DELAY_S = 1.0
_MAX_LLM_CALLS = 3
_MAX_LISTED_BOOKS = 20
_TYPING_DELAY_S = 0.02

_HELP_PHRASES = frozenset({"help", "help me", "what can you do", "commands", "options"})
_SEARCH_PHRASES = frozenset(
    {
        "search",
        "search books",
        "search for books",
        "search for a book",
        "search for another book",
        "i want to search for a book",
        "find books",
        "find a book",
    }
)
_LOG_PHRASES = frozenset({"log pages", "log more pages", "log another book"})

_NEXT_MESSAGE = re.compile(r"^[ \t]*>+", re.MULTILINE)
_SENTENCE_END = re.compile(r"[.!?…।][\"'”’)*]*$")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_QUOTE_OR_TITLE = re.compile(r'[“"][^”"]*(?:[”"]|$)|\*(?=\S)[^*]*(?:\*|$)')
_YEAR = re.compile(r"\b(?:1\d{3}|20\d{2})(?![.,]?\d| ?page)")
_NEXT_WORD = re.compile(r"\D{0,5}")


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "").lstrip("0") or "0" for n in _NUMBER.findall(text)}


def _claims(text: str) -> str:
    return _QUOTE_OR_TITLE.sub(lambda name: " " * len(name[0]), text)


def _in_latin_letters(text: str) -> bool:
    letters = [unicodedata.name(char, "") for char in text if char.isalpha()]
    return bool(letters) and all("LATIN" in name for name in letters)


def _reply_in(text: str) -> str:
    reply = _NEXT_MESSAGE.split(text, maxsplit=1)[0].strip()
    first_line = reply.partition("\n")[0].rstrip()
    return first_line if _SENTENCE_END.search(first_line) else reply


def _next_messages(text: str) -> list[str]:
    _, *lines = _NEXT_MESSAGE.split(text)
    return [line.partition("\n")[0].strip() for line in lines]


def _last_week() -> str:
    today = datetime.now(UTC)
    yesterday, *earlier = (
        f"{today - timedelta(days=ago):%A %Y-%m-%d}" for ago in range(1, 8)
    )
    counted = (f"{ago} days ago {day}" for ago, day in enumerate(earlier, start=2))
    return f"Yesterday was {yesterday}, {', '.join(counted)}."


def _replay(calls: list[dict], turn: int) -> list[BaseMessage]:
    if not calls:
        return []
    calls = [
        {**call, "args": with_days_ago(call["args"]), "id": f"{turn}.{i}"}
        for i, call in enumerate(calls)
    ]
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


def _result(elements: list[dict], suggestions: list[Chip]) -> dict:
    return {"response": ui.composite(elements), "suggestions": suggestions}


class RouterAgent:
    def __init__(
        self,
        llm: BaseChatModel | None,
        context: dict,
        stream_callback: Callable[[dict], Awaitable[None]],
    ):
        self.llm = llm
        self.context = context
        self._stream = stream_callback
        self.calls: list[dict] = []
        self._known: set[str] = set()
        self._in_view: set[str] = set()
        self._on_screen: list[str] = []
        self._next_messages: list[str] = []

    async def run(self, request: ChatRequest, history: list[dict]) -> dict:
        intercepted = None if request.action_data else self._intercept(request.message)
        if intercepted is not None:
            return intercepted

        if self.llm is None:
            return self._error_result("The AI isn't set up. Add an OPENAI_API_KEY.")

        messages = self._build_messages(history, request)
        self._known = _numbers(" ".join(str(message.content) for message in messages))
        messages.insert(1, SystemMessage(content=_last_week()))
        if history:
            last_reply = history[-1].get("ui_payload") or {}
            self._in_view = ui.books_on(last_reply.get("elements", []))
            self._on_screen = ui.titles_on(last_reply.get("elements", []))
        results = []
        reply = ""
        llm_calls = _MAX_LLM_CALLS
        if request.action_data:
            self.context["clicked"] = True
            click = self._as_tool_call(request.action_data)
            results = await self._run_tools(click, messages, alone=False)
            if results and results[0]["asks"]:
                return self._answer("", results)
            llm_calls = 1
        for calls_left in reversed(range(llm_calls)):
            response = await self._call_llm(messages, may_use_tools=calls_left > 0)
            if response is None:
                break
            if response.tool_calls:
                if response.content:
                    await self._stream({"type": "text_restart"})
                alone = not results and len(response.tool_calls) == 1
                results += await self._run_tools(response, messages, alone)
                if results and results[0]["complete"]:
                    reply = ui.spoken(results[0]["elements"])
                    self._next_messages = results[0]["next_messages"]
                    break
                continue

            reply = _reply_in(response.content)
            self._next_messages = _next_messages(response.content)
            if not reply:
                logger.warning("The LLM replied with nothing")
                continue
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
            chips = blend(self._after_talking(reply), self._next_messages)
            return _result([ui.text(reply)], chips)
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
                    text = _reply_in(response.content)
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

    def _intercept(self, message: str) -> dict | None:
        """Answer requests whose reply is fixed without calling the LLM."""
        message = message.strip().lower().rstrip("?!.")
        suggest = self.context["suggest"]
        if message in _HELP_PHRASES:
            return _result([ui.help_card()], suggest.anytime())
        if message in _SEARCH_PHRASES:
            question = "What are you looking for? A title, an author or a topic works."
            return _result([ui.text(question)], suggest.search_ideas())
        if message in _LOG_PHRASES:
            question = "Which book did you read? Pick one, or type another."
            chips = suggest.books_to_log(another=message == "log another book")
            return _result([ui.text(question)], chips) if chips else None
        return None

    @staticmethod
    def _as_tool_call(click: ChatActionData) -> AIMessage:
        call = {"name": click.action, "args": click.payload, "id": "click"}
        return AIMessage(content="", tool_calls=[call])

    async def _run_tools(
        self, response: AIMessage, messages: list[BaseMessage], alone: bool
    ) -> list[dict]:
        already_run = [
            (call["name"], call["args"]) for call in self.calls if not call["failed"]
        ]
        messages.append(response)

        results = []
        for call in response.tool_calls:
            name, args = call["name"], as_meant(call["args"], self.context)
            ready, failed, again = "", False, False
            last_log = self.context["last_log"]
            already_undone = (
                name == "undo_last_log"
                and last_log.get("just_now")
                and last_log["args"].get("action") == "replace"
            )
            if already_undone or (name, args) in already_run:
                outcome = "Already done."
            else:
                await self._stream(ui.progress(TOOL_STATUS.get(name, "One moment…")))
                try:
                    result = await execute_tool(name, args, self.context)
                except TryAgain as advice:
                    outcome, failed, again = str(advice), True, True
                else:
                    await self._show(name, result, alone)
                    results.append(result)
                    shown = ui.on_screen(result["elements"]) or "nothing"
                    where = result["hidden"] or "On screen"
                    outcome = f"{ui.spoken(result['elements'])}\n{where}: {shown}"
                    ready = ready_made(result["suggestions"])
                    failed = result["failed"] or result["asks"]
                made = {
                    "name": name,
                    "args": args,
                    "outcome": outcome,
                    "failed": failed,
                    "again": again,
                }
                self.calls.append(made)
                self.context["last_log"] = last_log_after(
                    {**made, "just_now": not failed}, last_log
                )
            messages.append(
                ToolMessage(content=outcome + ready, tool_call_id=call["id"])
            )
        return results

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
        if result["complete"]:
            for word in re.findall(r"\S+\s*", text):
                await self._type(word)
                await asyncio.sleep(_TYPING_DELAY_S)
        if not result["hidden"]:
            for card in _cards(result["elements"]):
                await self._stream(card)

    def _unknown(self, text: str) -> set[str]:
        return _numbers(_YEAR.sub("", _claims(text))) - self._known

    def _checked(self, text: str) -> str:
        for number in _NUMBER.finditer(_claims(text)):
            after = _NEXT_WORD.match(text, number.end())[0]
            may_be_pages = len(after) < len(" page") and self._unknown(
                number[0] + " page"
            )
            if not after or may_be_pages or self._unknown(number[0] + after):
                return text[: number.start()]
        return text

    async def _type(self, content: str) -> str:
        if content:
            await self._stream({"type": "text_chunk", "content": content})
        return content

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

        last = results[-1]
        chips = last["suggestions"]
        if last["asks"] and (not reply or "?" in reply):
            return _result(answer, chips)
        if callable(chips):
            chips = chips(reply)
        if last["asks"] or last["in_words"] or not chips:
            chips = self._after_talking(reply)
        return _result(answer, blend(chips, self._next_messages))

    def _after_talking(self, reply: str) -> list[Chip]:
        found = self.context["metadata"].get("recent_search_results") or []
        return self.context["suggest"].after_talking(reply, self._on_screen, found)

    def _build_messages(
        self, history: list[dict], request: ChatRequest
    ) -> list[BaseMessage]:
        messages = [
            SystemMessage(content=SYSTEM_PROMPT),
            SystemMessage(content=self._situation()),
        ]
        for turn, past in enumerate(history):
            if past["role"] == "user":
                messages.append(HumanMessage(content=past["content"]))
            else:
                messages += _replay(past.get("tool_calls") or [], turn)
                messages.append(AIMessage(content=past["content"]))

        if request.said:
            letters = LATIN_LETTERS if _in_latin_letters(request.said) else ""
            messages += [
                HumanMessage(content=request.said),
                SystemMessage(content=LANGUAGE_REMINDER + letters),
            ]
        if request.action_data:
            messages.append(SystemMessage(content=TAP_REMINDER))
        return messages

    def _situation(self) -> str:
        today = datetime.now(UTC)
        lines = [
            "Right now, with everything they have told you so far already saved:",
            f"Today is {today:%A} {today.day} {today:%B %Y} ({today:%Y-%m-%d}).",
        ]

        reading = self.context["reading"]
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
    def _error_result(message: str) -> dict:
        return _result([ui.text(message, style="error")], AFTER_ERROR)
