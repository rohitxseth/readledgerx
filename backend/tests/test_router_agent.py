"""
Tests for RouterAgent: what it answers without the LLM, how it loops over tool
results, and what it tells the LLM about the conversation so far.
"""

import json
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from langchain_core.messages import AIMessageChunk, ToolMessage

from app.chat import router_agent, ui
from app.chat.prompt import SYSTEM_PROMPT
from app.chat.router_agent import RouterAgent
from app.schemas.models import BookProgress


class _RecordingLLM:
    """Stands in for the chat model and records whether anything touched it."""

    def __init__(self):
        self.used = False

    def bind_tools(self, *args, **kwargs):
        self.used = True
        raise RuntimeError("LLM must not be called for an intercepted request")


def _agent(llm="recording"):
    return RouterAgent(
        llm=_RecordingLLM() if llm == "recording" else llm, metadata={}, context={}
    )


def _text(message: str) -> dict:
    return {"message": message, "message_type": "text", "action_data": None}


def _click(action: str, payload: dict) -> dict:
    return {"message": "", "message_type": "action_click",
            "action_data": {"action": action, "payload": payload}}


def _element_types(result: dict) -> list[str]:
    return [el["type"] for el in result["response"]["elements"]]


# ---------------------------------------------------------------------------
# Everything else still reaches the agent
# ---------------------------------------------------------------------------

REACHES_THE_AGENT = [
    # genuine searches — these must keep returning results
    "search sci-fi books",
    "books by Ayn Rand",
    "books about stoicism",
    "search science fiction",
    "suggest a book",
    "what should I read next?",
    "any good books?",
    "books about recommendation systems",
    "search for books recommended by Bill Gates",
    "track The Recommendation",
    "log 20 pages of Suggestion Box",
    "I'm looking for a book called Dune",
    # other intents, including last round's aggregate questions
    "I read 40 pages of Dune",
    "show my progress",
    "what is my most read book?",
    "what did I read most recently?",
    "which book am I closest to finishing?",
]


@pytest.mark.parametrize("message", REACHES_THE_AGENT)
def test_other_messages_are_not_intercepted(message):
    assert _agent()._intercept(_text(message)) is None


def test_action_clicks_are_not_intercepted():
    click = _click("log_reading", {"book_title": "Help"})
    assert _agent()._intercept(click) is None


# ---------------------------------------------------------------------------
# Regression: help moved into the same intercept
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("message", ["help", "Help!", "what can you do?"])
async def test_help_is_still_intercepted(message):
    agent = _agent()
    result = await agent.run(_text(message), history=[])

    assert agent.llm.used is False
    assert _element_types(result) == ["help_card"]


def test_every_element_type_is_one_the_renderer_handles():
    """BduiRenderer returns null for unknown types, so a typo renders nothing."""
    renderer = (
        Path(__file__).resolve().parents[2]
        / "frontend" / "src" / "components" / "BduiRenderer.jsx"
    )
    if not renderer.exists():
        pytest.skip("frontend not present in this checkout")

    handled = set(re.findall(r'case "(\w+)"', renderer.read_text()))
    emitted = {
        element["type"]
        for element in [
            ui.text(""),
            ui.action_buttons([]),
            ui.progress(""),
            ui.book_progress_card({}),
            ui.book_list([]),
            ui.composite([]),
            ui.help_card(),
        ]
    }
    assert emitted == handled


# ---------------------------------------------------------------------------
# LLM retries never duplicate text the client has already seen
# ---------------------------------------------------------------------------

class _ScriptedLLM:
    """Each call to astream plays the next attempt; exceptions are raised in place."""

    def __init__(self, *attempts):
        self.attempts = list(attempts)
        self.calls = 0
        self.tool_choices = []
        self.seen = []

    def bind_tools(self, tools, tool_choice=None):
        self.tool_choices.append(tool_choice)
        return self

    async def astream(self, messages):
        self.calls += 1
        self.seen.append(list(messages))
        for item in self.attempts.pop(0):
            if isinstance(item, Exception):
                raise item
            yield item


def _streaming_agent(llm, events):
    async def record(element):
        events.append(element)

    return RouterAgent(llm=llm, metadata={}, context={}, stream_callback=record)


@pytest.fixture(autouse=True)
def _no_retry_delay(monkeypatch):
    monkeypatch.setattr(router_agent, "_LLM_RETRY_DELAY_S", 0)


async def test_a_reply_the_llm_writes_twice_is_shown_once():
    parts = ["Enjoy", " it tonight!", "\nEnjoy", " the book!"]
    llm = _ScriptedLLM([AIMessageChunk(content=part) for part in parts])
    events = []
    result = await _streaming_agent(llm, events).run(_text("I'll read Dune tonight"), history=[])

    assert [event["content"] for event in events] == ["Enjoy", " it tonight!"]
    assert result["response"]["elements"] == [ui.text("Enjoy it tonight!")]


async def test_no_retry_once_text_has_streamed_to_the_client():
    llm = _ScriptedLLM(
        [AIMessageChunk(content="Half an ans"), RuntimeError("connection dropped")],
        [AIMessageChunk(content="A second, different answer")],
    )
    events = []
    result = await _streaming_agent(llm, events).run(_text("hi"), history=[])

    assert llm.calls == 1
    assert [e["content"] for e in events] == ["Half an ans"]
    assert result["response"]["elements"][0]["style"] == "error"


async def test_a_failure_before_any_text_is_retried():
    llm = _ScriptedLLM([RuntimeError("timeout")], [AIMessageChunk(content="Recovered")])
    events = []
    result = await _streaming_agent(llm, events).run(_text("hi"), history=[])

    assert llm.calls == 2
    assert result["response"]["elements"][0]["content"] == "Recovered"


async def test_without_a_stream_a_partial_answer_is_retried():
    """Over REST nothing reaches the client until the turn ends, so retrying is safe."""
    llm = _ScriptedLLM(
        [AIMessageChunk(content="Half"), RuntimeError("connection dropped")],
        [AIMessageChunk(content="Whole answer")],
    )
    agent = _agent(llm=llm)
    result = await agent.run(_text("hi"), history=[])

    assert llm.calls == 2
    assert result["response"]["elements"][0]["content"] == "Whole answer"


async def test_a_tool_failure_propagates_without_rerunning_the_llm(monkeypatch):
    """Retrying here would re-run tools that may already have written."""
    call = AIMessageChunk(
        content="",
        tool_call_chunks=[{"name": "undo_last_log", "args": "{}", "id": "c1", "index": 0}],
    )
    llm = _ScriptedLLM([call], [call])

    async def failing_tool(name, args, context):
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(router_agent, "execute_tool", failing_tool)
    with pytest.raises(RuntimeError, match="database unavailable"):
        await _agent(llm=llm).run(_text("undo that"), history=[])
    assert llm.calls == 1


def _calls(*calls: tuple[str, dict]) -> list[AIMessageChunk]:
    return [
        AIMessageChunk(
            content="",
            tool_call_chunks=[
                {"name": name, "args": json.dumps(args), "id": f"c{i}", "index": i}
                for i, (name, args) in enumerate(calls)
            ],
        )
    ]


def _says(text: str) -> list[AIMessageChunk]:
    return [AIMessageChunk(content=text)]


def _progress(title="Dune", pages_read=60, book_id="b1") -> dict:
    return {
        "book_id": book_id,
        "title": title,
        "authors": ["Frank Herbert"],
        "pages_read": pages_read,
        "total_pages": 412,
        "progress_percentage": round(pages_read / 412 * 100, 2),
        "last_read_date": "2026-12-30T00:00:00",
    }


def _logged(**progress) -> dict:
    return {
        "elements": [
            ui.text("Logged **20 pages** of **'Dune'**.", style="success"),
            ui.book_progress_card(_progress(**progress)),
            ui.action_buttons([ui.button("Log More Pages", "log_reading")]),
        ],
        "suggestions": ["Show my progress"],
        "metadata_updates": {},
    }


@pytest.fixture
def tool_runs(monkeypatch):
    runs = []

    async def execute_tool(name, args, context):
        runs.append((name, args))
        return _logged()

    monkeypatch.setattr(router_agent, "execute_tool", execute_tool)
    return runs


LOG = ("log_reading", {"book_title": "Dune", "pages": 20})


async def test_the_reply_follows_the_card_and_replaces_the_fixed_text(tool_runs):
    llm = _ScriptedLLM(_calls(LOG), _says("Nice, that's 20 more. You're at 60 of 412."))
    result = await _agent(llm=llm).run(_text("I read 20 pages of Dune"), history=[])

    assert _element_types(result) == ["book_progress", "text", "action_buttons"]
    assert result["response"]["elements"][1]["content"].startswith("Nice")
    assert result["suggestions"] == ["Show my progress"]


async def test_the_llm_reads_the_result_before_it_replies(tool_runs):
    llm = _ScriptedLLM(_calls(LOG), _says("Done."))
    await _agent(llm=llm).run(_text("I read 20 pages of Dune"), history=[])

    seen = llm.seen[1][-1]
    assert isinstance(seen, ToolMessage)
    assert "Logged **20 pages**" in seen.content
    assert "On screen: Dune by Frank Herbert: 60 of 412 pages (14%), 352 left" in seen.content


async def test_the_llm_is_told_when_a_result_is_not_on_screen(monkeypatch):
    async def execute_tool(name, args, context):
        return {"elements": [ui.text("**135 pages** this week.")], "suggestions": [], "metadata_updates": {}}

    monkeypatch.setattr(router_agent, "execute_tool", execute_tool)
    llm = _ScriptedLLM(_calls(("reading_stats", {})), _says("135 this week."))
    await _agent(llm=llm).run(_text("how much did I read this week?"), history=[])

    assert llm.seen[1][-1].content == "**135 pages** this week.\nOn screen: nothing"


def test_the_prompt_holds_no_number_a_reply_could_borrow():
    assert not re.search(r"\d", SYSTEM_PROMPT)


async def test_a_button_runs_its_own_tool_and_the_llm_only_replies(tool_runs):
    payload = {"book_title": "Dune", "google_books_id": "vol_1"}
    llm = _ScriptedLLM(_says("Dune is on your list."))
    result = await _agent(llm=llm).run(_click("start_tracking", payload), history=[])

    [(name, args)] = tool_runs
    assert (name, args) == ("start_tracking", {**payload, "action_data": {"action": name, "payload": payload}})
    assert llm.tool_choices == ["none"]
    assert _element_types(result) == ["book_progress", "text", "action_buttons"]


async def test_a_button_still_works_when_the_llm_is_down(tool_runs):
    llm = _ScriptedLLM([RuntimeError("down")], [RuntimeError("down")])
    result = await _agent(llm=llm).run(_click("show_progress", {}), history=[])

    assert _element_types(result) == ["text", "book_progress", "action_buttons"]


async def test_a_failed_reply_keeps_the_fixed_text(tool_runs):
    llm = _ScriptedLLM(_calls(LOG), [RuntimeError("down")], [RuntimeError("down")])
    result = await _agent(llm=llm).run(_text("I read 20 pages of Dune"), history=[])

    assert tool_runs == [LOG]
    assert _element_types(result) == ["text", "book_progress", "action_buttons"]
    assert result["response"]["elements"][0]["content"].startswith("Logged")


async def test_fixed_text_for_several_calls_shares_one_card_and_set_of_buttons(tool_runs):
    more = ("log_reading", {"book_title": "Dune", "pages": 5})
    llm = _ScriptedLLM(_calls(LOG, more), _says("That's 25 pages in all."))
    result = await _agent(llm=llm).run(_text("20 pages of Dune, then 5 more"), history=[])

    assert tool_runs == [LOG, more]
    assert _element_types(result) == ["text", "text", "book_progress", "action_buttons"]


@pytest.mark.parametrize("reply, kept", [
    ("You're at 60 of 412, 14% in.", True),
    ("That's 352 to go.", True),
    ("Twenty more pages down.", True),
    ("Only 351 to go.", False),
    ("You're 15% in.", False),
])
async def test_a_number_the_data_does_not_contain_is_never_shown(tool_runs, reply, kept):
    llm = _ScriptedLLM(_calls(LOG), _says(reply))
    result = await _agent(llm=llm).run(_text("I read 20 pages of Dune"), history=[])

    texts = [el["content"] for el in result["response"]["elements"] if el["type"] == "text"]
    assert texts == [reply if kept else "Logged **20 pages** of **'Dune'**."]


async def test_a_lookup_can_lead_to_a_write(tool_runs):
    lookup = ("show_progress", {"sort_by": "last_read", "limit": 1})
    llm = _ScriptedLLM(_calls(lookup), _calls(LOG), _says("Logged."))
    await _agent(llm=llm).run(_text("log 20 pages of my latest book"), history=[])

    assert tool_runs == [lookup, LOG]
    assert llm.tool_choices == [None, None, "none"]


async def test_a_write_repeated_in_a_later_step_runs_once(tool_runs):
    llm = _ScriptedLLM(_calls(LOG), _calls(LOG), _says("Logged."))
    await _agent(llm=llm).run(_text("I read 20 pages of Dune"), history=[])

    assert tool_runs == [LOG]
    assert llm.seen[2][-1].content == "Already done."


async def test_the_same_write_twice_in_one_step_runs_twice(tool_runs):
    llm = _ScriptedLLM(_calls(LOG, LOG), _says("Both logged."))
    await _agent(llm=llm).run(_text("20 pages of Dune, twice"), history=[])

    assert tool_runs == [LOG, LOG]


async def test_two_updates_to_one_book_show_its_latest_card(monkeypatch):
    outcomes = [_logged(pages_read=40), _logged(pages_read=70)]

    async def execute_tool(name, args, context):
        return outcomes.pop(0)

    monkeypatch.setattr(router_agent, "execute_tool", execute_tool)
    llm = _ScriptedLLM(_calls(("undo_last_log", {}), LOG), _says("Fixed."))
    result = await _agent(llm=llm).run(_text("undo that, it was 30"), history=[])

    assert _element_types(result) == ["book_progress", "text", "action_buttons"]
    assert result["response"]["elements"][0]["data"]["pages_read"] == 70


async def test_cards_stream_first_and_the_fixed_text_never_does(tool_runs):
    events = []
    llm = _ScriptedLLM(_calls(LOG), _says("Nice."))
    await _streaming_agent(llm, events).run(_text("I read 20 pages of Dune"), history=[])

    assert [e["type"] for e in events] == ["progress", "book_progress"]


async def test_an_empty_answer_is_an_error_not_a_blank_bubble():
    result = await _agent(llm=_ScriptedLLM(_says(""))).run(_text("hi"), history=[])
    assert result["response"]["elements"][0]["style"] == "error"


async def test_what_a_tool_remembers_is_saved(monkeypatch):
    async def execute_tool(name, args, context):
        return {**_logged(), "metadata_updates": {"recent_search_results": [1]}}

    monkeypatch.setattr(router_agent, "execute_tool", execute_tool)
    llm = _ScriptedLLM(_calls(LOG), _says("Done."))
    result = await _agent(llm=llm).run(_text("books about sand"), history=[])

    assert result["session_updates"] == {"metadata": {"recent_search_results": [1]}}


def _reading(count=1) -> list[BookProgress]:
    return [
        BookProgress(**{**_progress(title=f"Book {i}"), "book_id": uuid.uuid4()})
        for i in range(count)
    ]


def _briefing(**context) -> str:
    agent = RouterAgent(llm=None, metadata={}, context=context)
    return agent._build_messages([], _text("hi"))[0].content


def test_it_knows_the_date_and_the_reading_list():
    briefing = _briefing(reading=_reading())
    today = datetime.now(UTC)

    assert f"{today:%A} {today.day} {today:%B %Y} ({today:%Y-%m-%d})" in briefing
    assert (
        "- Book 0 by Frank Herbert: 60 of 412 pages (14%), 352 left, last read 2026-12-30"
        in briefing
    )


def test_a_long_reading_list_is_cut_short():
    briefing = _briefing(reading=_reading(23))
    assert "Book 19" in briefing and "Book 20" not in briefing
    assert "- and 3 more" in briefing


def test_it_knows_when_nothing_is_tracked():
    assert "They aren't tracking any books yet." in _briefing(reading=[])


def test_a_list_on_screen_is_numbered_and_comes_before_the_reply():
    books = [
        {"title": title, "authors": ["A. Author"], "page_count": 200, "google_books_id": f"v{i}"}
        for i, title in enumerate(["Meditations", "Stoicism"], start=1)
    ]
    response = ui.composite([ui.book_list(books), ui.text("Start with the first.")])
    stored = {"role": "assistant", "content": "Start with the first.", "ui_payload": response}

    messages = _agent()._build_messages([stored], _text("track the second one"))

    assert [type(m).__name__ for m in messages] == [
        "SystemMessage", "SystemMessage", "AIMessage", "HumanMessage",
    ]
    assert "2. Stoicism by A. Author, 200 pages [id v2]" in messages[1].content
    assert messages[2].content == "Start with the first."


def test_an_earlier_reply_without_cards_adds_nothing_else():
    stored = {"role": "assistant", "content": "Hi!", "ui_payload": ui.composite([ui.text("Hi!")])}
    messages = _agent()._build_messages([stored], _text("and now?"))
    assert [type(m).__name__ for m in messages[1:]] == ["AIMessage", "HumanMessage"]
