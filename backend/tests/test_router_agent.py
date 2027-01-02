"""
Tests for RouterAgent: what it answers without the LLM, how it loops over tool
results, and what it tells the LLM about the conversation so far.
"""

import json
import re
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from langchain_core.messages import AIMessageChunk, ToolMessage

from app.chat import router_agent, ui
from app.chat.prompt import (
    LANGUAGE_REMINDER,
    LATIN_LETTERS,
    SYSTEM_PROMPT,
    TAP_REMINDER,
)
from app.chat.router_agent import RouterAgent
from app.chat.suggestions import Suggestions
from app.chat.tools import TryAgain
from app.schemas.chat import ChatRequest
from app.schemas.models import BookProgress
from tests.conftest import make_book


class _RecordingLLM:
    """Stands in for the chat model and records whether anything touched it."""

    def __init__(self):
        self.used = False

    def bind_tools(self, *args, **kwargs):
        self.used = True
        raise RuntimeError("LLM must not be called for an intercepted request")


async def _ignore(element):
    pass


def _agent(llm="recording", stream=_ignore, **context):
    context = {"metadata": {}, "reading": [], "said": "", "last_log": {}, **context}
    return RouterAgent(
        _RecordingLLM() if llm == "recording" else llm,
        {"suggest": Suggestions(context["reading"], {}), **context},
        stream,
    )


def _text(message: str) -> ChatRequest:
    return ChatRequest(message=message)


def _click(action: str, payload: dict, label: str = "") -> ChatRequest:
    return ChatRequest(message=label, action_data={"action": action, "payload": payload})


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
    assert _agent()._intercept(message) is None


async def test_action_clicks_are_not_intercepted(tool_runs):
    click = _click("log_reading", {"book_title": "Help"}, label="Help")
    await _agent(llm=_ScriptedLLM(_says("Done."))).run(click, history=[])
    assert tool_runs == [("log_reading", {"book_title": "Help"})]


# ---------------------------------------------------------------------------
# Regression: help moved into the same intercept
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("message", ["help", "Help!", "what can you do?"])
async def test_help_is_still_intercepted(message):
    agent = _agent()
    result = await agent.run(_text(message), history=[])

    assert agent.llm.used is False
    assert _element_types(result) == ["help_card"]


@pytest.mark.parametrize("message", ["Search books", "find a book", "Search for another book"])
async def test_a_search_for_nothing_in_particular_asks_what_for(message):
    agent = _agent()
    result = await agent.run(_text(message), history=[])

    assert agent.llm.used is False
    assert _element_types(result) == ["text"]
    assert result["suggestions"] == agent.context["suggest"].search_ideas()


@pytest.mark.parametrize(
    "message, titles", [("Log pages", ["Dune", "Emma"]), ("log another book", ["Emma"])]
)
async def test_log_pages_offers_the_books_they_are_reading(message, titles):
    reading = [BookProgress(**_progress(title, book_id=uuid.uuid4())) for title in ("Dune", "Emma")]
    agent = _agent(reading=reading)
    result = await agent.run(_text(message), history=[])

    assert agent.llm.used is False
    assert [chip["label"] for chip in result["suggestions"]] == titles


def test_log_pages_without_a_book_is_left_to_the_llm():
    assert _agent()._intercept("Log pages") is None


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


def _streaming_agent(llm, events, **context):
    async def record(element):
        events.append(element)

    return _agent(llm, record, **context)


def _typed(events: list[dict]) -> str:
    return "".join(e["content"] for e in events if e["type"] == "text_chunk")


@pytest.fixture(autouse=True)
def _no_delays(monkeypatch):
    monkeypatch.setattr(router_agent, "_LLM_RETRY_DELAY_S", 0)
    monkeypatch.setattr(router_agent, "_TYPING_DELAY_S", 0)


async def test_a_reply_the_llm_writes_twice_is_shown_once():
    parts = ["Enjoy", " it tonight!", "\n> Is it long?", "\n\nEnjoy", " the book!\n> Is it long?"]
    llm = _ScriptedLLM([AIMessageChunk(content=part) for part in parts])
    events = []
    result = await _streaming_agent(llm, events).run(_text("I'll read Dune tonight"), history=[])

    assert [event["content"] for event in events] == ["Enjoy", " it tonight!"]
    assert result["response"]["elements"] == [ui.text("Enjoy it tonight!")]


@pytest.mark.parametrize("written, shown", [
    ("Enjoy it tonight!\nEnjoy the book tonight!\n> Is it long?", "Enjoy it tonight!"),
    ("“Enjoy it tonight!”\nEnjoy it.", "“Enjoy it tonight!”"),
    ("Pages turn softly,\nmoonlight on the sill\n\n> Another one", "Pages turn softly,\nmoonlight on the sill"),
    ("Three ways in:\n- a short one\n- a loud one\n> Which is best?", "Three ways in:\n- a short one\n- a loud one"),
])
async def test_a_reply_ends_where_its_first_sentence_does_or_keeps_its_lines(written, shown):
    events = []
    llm = _ScriptedLLM([AIMessageChunk(content=part) for part in re.findall(r"\S+\s*", written)])
    result = await _streaming_agent(llm, events).run(_text("hi"), history=[])

    assert result["response"]["elements"] == [ui.text(shown)]
    assert "".join(event["content"] for event in events) == shown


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


def _tool_result(*elements: dict, **more) -> dict:
    return {
        "elements": list(elements),
        "suggestions": ["Show my progress"],
        "failed": False,
        "suggests": False,
        "asks": False,
        "in_words": False,
        "next_messages": [],
        **more,
    }


def _logged(**progress) -> dict:
    return _tool_result(
        ui.text("Logged **20 pages** of **'Dune'**.", style="success"),
        ui.book_progress_card(_progress(**progress)),
    )


@pytest.fixture
def tool_runs(monkeypatch):
    runs = []

    async def execute_tool(name, args, context):
        runs.append((name, args))
        return _logged()

    monkeypatch.setattr(router_agent, "execute_tool", execute_tool)
    return runs


@pytest.fixture
def play(monkeypatch):
    def script(*outcomes):
        remaining = list(outcomes)

        async def execute_tool(name, args, context):
            outcome = remaining.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        monkeypatch.setattr(router_agent, "execute_tool", execute_tool)

    return script


LOG = ("log_reading", {"book_title": "Dune", "pages": 20})


async def test_the_reply_follows_the_card_and_replaces_the_fixed_text(tool_runs):
    llm = _ScriptedLLM(_calls(LOG), _says("Nice, that's 20 more. You're at 60 of 412."))
    result = await _agent(llm=llm).run(_text("I read 20 pages of Dune"), history=[])

    assert _element_types(result) == ["book_progress", "text"]
    assert result["response"]["elements"][1]["content"].startswith("Nice")
    assert result["suggestions"] == ["Show my progress"]


async def test_the_llm_reads_the_result_before_it_replies(tool_runs):
    llm = _ScriptedLLM(_calls(LOG), _says("Done."))
    await _agent(llm=llm).run(_text("I read 20 pages of Dune"), history=[])

    seen = llm.seen[1][-1]
    assert isinstance(seen, ToolMessage)
    assert "Logged **20 pages**" in seen.content
    assert "On screen: Dune by Frank Herbert: 60 of 412 pages (14%), 352 left" in seen.content


async def test_the_llm_is_told_when_a_result_is_not_on_screen(play):
    play(_tool_result(ui.text("**135 pages** this week.")))
    llm = _ScriptedLLM(_calls(("reading_stats", {})), _says("135 this week."))
    await _agent(llm=llm).run(_text("how much did I read this week?"), history=[])

    assert llm.seen[1][-1].content.startswith("**135 pages** this week.\nOn screen: nothing")


def test_the_prompt_holds_no_number_a_reply_could_borrow():
    assert not re.search(r"\d", SYSTEM_PROMPT)


async def test_a_button_runs_its_own_tool_and_the_llm_only_replies(tool_runs):
    payload = {"book_title": "Dune", "google_books_id": "vol_1"}
    llm = _ScriptedLLM(_says("Dune is on your list."))
    result = await _agent(llm=llm).run(_click("start_tracking", payload), history=[])

    assert tool_runs == [("start_tracking", payload)]
    assert llm.tool_choices == ["none"]
    assert _element_types(result) == ["book_progress", "text"]


async def test_a_button_still_works_when_the_llm_is_down(tool_runs):
    llm = _ScriptedLLM([RuntimeError("down")], [RuntimeError("down")])
    result = await _agent(llm=llm).run(_click("show_progress", {}), history=[])

    assert _element_types(result) == ["text", "book_progress"]


async def test_a_failed_reply_keeps_the_fixed_text(tool_runs):
    llm = _ScriptedLLM(_calls(LOG), [RuntimeError("down")], [RuntimeError("down")])
    result = await _agent(llm=llm).run(_text("I read 20 pages of Dune"), history=[])

    assert tool_runs == [LOG]
    assert _element_types(result) == ["text", "book_progress"]
    assert result["response"]["elements"][0]["content"].startswith("Logged")


async def test_fixed_text_for_several_calls_shares_one_card(tool_runs):
    more = ("log_reading", {"book_title": "Dune", "pages": 5})
    down = [RuntimeError("down")]
    llm = _ScriptedLLM(_calls(LOG, more), down, down)
    result = await _agent(llm=llm).run(_text("20 pages of Dune, then 5 more"), history=[])

    assert tool_runs == [LOG, more]
    assert _element_types(result) == ["text", "text", "book_progress"]


@pytest.mark.parametrize("reply", [
    "You're at 60 of 412, 14% in.",
    "That's 352 to go.",
    "Twenty more pages down.",
    "It's a denser read than *1984*.",
    "Next time, just say “I read 45 pages”.",
    "It came out in 1965, two years before the 1967 moon novels.",
])
async def test_a_reply_may_use_years_and_numbers_from_the_data_titles_and_examples(tool_runs, reply):
    llm = _ScriptedLLM(_calls(LOG), _says(reply))
    result = await _agent(llm=llm).run(_text("I read 20 pages of Dune"), history=[])

    assert ui.spoken(result["response"]["elements"]) == reply


@pytest.mark.parametrize("reply, number", [
    ("Only 351 to go.", "351"),
    ("You're 15% in.", "15"),
    ("It has 1488 pages.", "1488"),
    ("You've read 1,965 so far.", "1965"),
])
async def test_a_number_the_data_does_not_contain_is_taken_back(tool_runs, reply, number):
    events = []
    llm = _ScriptedLLM(_calls(LOG), _says(reply), _says("That's 352 to go."))
    result = await _streaming_agent(llm, events).run(_text("I read 20 pages of Dune"), history=[])

    assert llm.seen[2][-1].content.startswith(f"{number} isn't in the data.")
    assert number not in _typed(events)
    assert events[-2:] == [{"type": "text_restart"}, {"type": "text_chunk", "content": "That's 352 to go."}]
    assert ui.spoken(result["response"]["elements"]) == "That's 352 to go."


async def test_a_reply_that_keeps_inventing_numbers_gives_way_to_the_fixed_text(tool_runs):
    llm = _ScriptedLLM(_calls(LOG), _says("Only 351 to go."), _says("Only 350 to go."))
    result = await _agent(llm=llm).run(_text("I read 20 pages of Dune"), history=[])

    assert ui.spoken(result["response"]["elements"]) == "Logged **20 pages** of **'Dune'**."


async def test_a_number_can_be_looked_up_after_it_is_taken_back(play):
    play(_tool_result(ui.text("**135 pages** this week.")))
    llm = _ScriptedLLM(
        _says("About 140 pages."), _calls(("reading_stats", {})), _says("135 pages this week.")
    )
    result = await _agent(llm=llm).run(_text("how much did I read this week?"), history=[])

    assert ui.spoken(result["response"]["elements"]) == "135 pages this week."


async def test_a_number_is_typed_once_it_is_whole():
    parts = ["You're on page ", "6", "0", " of ", "412", "."]
    llm = _ScriptedLLM([AIMessageChunk(content=part) for part in parts])
    events = []
    agent = _streaming_agent(llm, events, reading=_reading())
    await agent.run(_text("how far am I?"), history=[])

    assert [e["content"] for e in events] == ["You're on page", " ", "60 of", " ", "412."]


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


def _replace(title, **more) -> tuple[str, dict]:
    args = {"basis": "correction", "action": "replace", "book_title": title, "pages": 20}
    return "log_reading", {**args, **more}


@pytest.mark.parametrize("calls, actions", [
    ([("undo_last_log", {}), _replace("Emma")], [None, "add"]),
    ([_replace("Emma"), ("undo_last_log", {})], ["replace"]),
    ([LOG, ("undo_last_log", {})], [None, None]),
    ([_replace("Emma"), _replace("Persuasion")], ["replace", "add"]),
    ([_replace("Emma"), _replace("Emma", pages=30)], ["replace", "replace"]),
])
async def test_one_message_takes_back_one_entry(tool_runs, calls, actions):
    last_log = {"name": "log_reading", "args": {"book_title": "Dune", "pages": 20}}
    llm = _ScriptedLLM(_calls(*calls), _says("Fixed."))
    await _agent(llm=llm, last_log=last_log).run(_text("sorry, wrong book"), history=[])

    assert [args.get("action") for _, args in tool_runs] == actions


async def test_a_correction_that_failed_is_still_one_when_it_is_tried_again(play):
    failed = {**_tool_result(ui.text("Couldn't find it.")), "failed": True}
    play(failed, _logged())
    llm = _ScriptedLLM(_calls(_replace("Emmma")), _calls(_replace("Emma")), _says("Fixed."))
    agent = _agent(llm=llm)
    await agent.run(_text("sorry, I meant Emmma"), history=[])

    assert [call["args"]["action"] for call in agent.calls] == ["replace", "replace"]


async def test_a_wrong_entry_can_still_be_undone_after_its_correction_failed(play):
    failed = {**_tool_result(ui.text("Couldn't find it.")), "failed": True}
    play(failed, _tool_result(ui.text("Undid 20 pages of Dune.")))
    llm = _ScriptedLLM(_calls(_replace("Emmma")), _calls(("undo_last_log", {})), _says("Undone."))
    agent = _agent(llm=llm)
    await agent.run(_text("sorry, I meant Emmma"), history=[])

    assert [call["name"] for call in agent.calls] == ["log_reading", "undo_last_log"]


async def test_two_updates_to_one_book_show_its_latest_card(play):
    play(_logged(pages_read=40), _logged(pages_read=70))
    llm = _ScriptedLLM(_calls(("undo_last_log", {}), LOG), _says("Fixed."))
    result = await _agent(llm=llm).run(_text("undo that, it was 30"), history=[])

    assert _element_types(result) == ["book_progress", "text"]
    assert result["response"]["elements"][0]["data"]["pages_read"] == 70


async def test_the_card_streams_first_and_then_the_reply_is_typed(tool_runs):
    events = []
    llm = _ScriptedLLM(_calls(LOG), _says("Nice."))
    await _streaming_agent(llm, events).run(_text("I read 20 pages of Dune"), history=[])

    assert [e["type"] for e in events] == ["progress", "book_progress", "text_chunk"]
    assert _typed(events) == "Nice."


async def test_text_before_a_tool_call_is_taken_back(tool_runs):
    [call] = _calls(LOG)
    events = []
    llm = _ScriptedLLM([AIMessageChunk(content="Let me see."), call], _says("Nice."))
    result = await _streaming_agent(llm, events).run(_text("I read 20 pages of Dune"), history=[])

    assert [e["type"] for e in events] == [
        "text_chunk", "text_restart", "progress", "book_progress", "text_chunk",
    ]
    assert ui.spoken(result["response"]["elements"]) == "Nice."


SUGGEST = ("recommend_books", {"books": [{"title": "Hyperion", "author": "Dan Simmons"}]})


def _suggested(pitch="Try *Hyperion*. It's as vast as *Dune*.", **more) -> dict:
    book = {"title": "Hyperion", "authors": ["Dan Simmons"], "page_count": 482, "google_books_id": "v1"}
    return _tool_result(ui.text(pitch), ui.book_list([book]), suggests=True, **more)


@pytest.mark.parametrize("pitch", ["Try *Hyperion*. It's as vast as *Dune*.", "Just 482 pages."])
async def test_a_suggestion_is_typed_and_its_card_follows(play, pitch):
    play(_suggested(pitch))
    events = []
    llm = _ScriptedLLM(_calls(SUGGEST))
    result = await _streaming_agent(llm, events).run(_text("what next?"), history=[])

    assert llm.calls == 1
    assert _typed(events) == pitch
    assert events[0]["type"] == "progress" and events[-1]["type"] == "book_list"
    assert _element_types(result) == ["text", "book_list"]
    assert ui.spoken(result["response"]["elements"]) == pitch


async def test_a_suggestion_with_a_number_nobody_checked_is_reworded(play):
    play(_suggested("It has 900 pages."))
    events = []
    llm = _ScriptedLLM(_calls(SUGGEST), _says("*Hyperion* is 482 pages."))
    result = await _streaming_agent(llm, events).run(_text("what next?"), history=[])

    assert "900" not in _typed(events)
    assert _element_types(result) == ["book_list", "text"]
    assert ui.spoken(result["response"]["elements"]) == "*Hyperion* is 482 pages."


async def test_a_suggestion_beside_a_save_gets_one_reply_for_both(play):
    play(_logged(), _suggested())
    llm = _ScriptedLLM(_calls(LOG, SUGGEST), _says("Logged. Try *Hyperion* next."))
    result = await _agent(llm=llm).run(_text("read 20 of Dune, what next?"), history=[])

    assert _element_types(result) == ["book_progress", "book_list", "text"]
    assert ui.spoken(result["response"]["elements"]) == "Logged. Try *Hyperion* next."


async def test_a_book_that_cannot_be_found_leads_to_another(play):
    play(TryAgain("Suggest a different book."), _suggested())
    other = ("recommend_books", {"books": [{"title": "Sandkings", "author": "Nobody"}]})
    llm = _ScriptedLLM(_calls(other), _calls(SUGGEST))
    result = await _agent(llm=llm).run(_text("what next?"), history=[])

    assert llm.seen[1][-1].content == "Suggest a different book."
    assert _element_types(result) == ["text", "book_list"]


def _just_shown(card: dict) -> list[dict]:
    response = ui.composite([card, ui.text("Here you go.")])
    return [{"role": "assistant", "content": "Here you go.", "ui_payload": response}]


async def test_cards_still_on_screen_are_not_shown_again(play):
    play(_logged())
    events = []
    llm = _ScriptedLLM(_calls(("show_progress", {})), _says("You're 14% in."))
    result = await _streaming_agent(llm, events).run(
        _text("how far is that?"), history=_just_shown(ui.book_list([_progress(), _progress("Emma")]))
    )

    assert [e["type"] for e in events] == ["progress", "text_chunk"]
    assert _element_types(result) == ["text"]
    assert "Still on screen: Dune by Frank Herbert" in llm.seen[1][-1].content


async def test_a_question_is_looked_up_but_answered_without_cards(play):
    play({**_logged(), "in_words": True})
    events = []
    llm = _ScriptedLLM(_calls(("show_progress", {})), _says("You're on page 60."))
    result = await _streaming_agent(llm, events).run(_text("how far am I?"), history=[])

    assert [e["type"] for e in events] == ["progress", "text_chunk"]
    assert _element_types(result) == ["text"]
    assert "Not on screen: Dune by Frank Herbert: 60 of 412 pages" in llm.seen[1][-1].content


async def test_a_suggestion_already_on_screen_needs_no_second_card(play):
    play(_suggested("Start with *Hyperion*."))
    [_, card] = _suggested()["elements"]
    llm = _ScriptedLLM(_calls(SUGGEST))
    result = await _agent(llm=llm).run(_text("which one first?"), history=_just_shown(card))

    assert result["response"]["elements"] == [ui.text("Start with *Hyperion*.")]


async def test_a_save_always_shows_its_card(tool_runs):
    llm = _ScriptedLLM(_calls(LOG), _says("Done."))
    result = await _agent(llm=llm).run(
        _text("undo that and log 20 again"), history=_just_shown(ui.book_progress_card(_progress()))
    )
    assert _element_types(result) == ["book_progress", "text"]


async def test_an_empty_answer_is_asked_for_again():
    llm = _ScriptedLLM(_says(""), _says("Hi!"))
    result = await _agent(llm=llm).run(_text("hi"), history=[])
    assert ui.spoken(result["response"]["elements"]) == "Hi!"


async def test_an_empty_answer_is_an_error_not_a_blank_bubble():
    result = await _agent(llm=_ScriptedLLM(_says(""))).run(_text("hi"), history=[])
    assert result["response"]["elements"][0]["style"] == "error"


def _reading(count=1, pages_read=60) -> list[BookProgress]:
    return [
        BookProgress(**{**_progress(f"Book {i}", pages_read), "book_id": uuid.uuid4()})
        for i in range(count)
    ]


def _briefing(**context) -> str:
    return _agent(**context)._build_messages([], _text("hi"))[1].content


def test_it_knows_the_date_and_the_reading_list():
    briefing = _briefing(reading=_reading())
    today = datetime.now(UTC)

    assert briefing.startswith("Right now, with everything they have told you so far already saved:")
    assert f"{today:%A} {today.day} {today:%B %Y} ({today:%Y-%m-%d})" in briefing
    assert (
        "- Book 0 by Frank Herbert: 60 of 412 pages (14%), 352 left, last read 2026-12-30"
        in briefing
    )


def test_it_is_told_the_date_of_each_day_last_week(monkeypatch):
    class NewYear(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2027, 1, 1, tzinfo=tz)

    monkeypatch.setattr(router_agent, "datetime", NewYear)
    assert router_agent._last_week() == (
        "Yesterday was Thursday 2026-12-31. The days before it: Wednesday 2026-12-30, "
        "Tuesday 2026-12-29, Monday 2026-12-28, Sunday 2026-12-27, Saturday 2026-12-26, "
        "Friday 2026-12-25."
    )


async def test_last_weeks_dates_are_no_excuse_for_a_number(monkeypatch):
    monkeypatch.setattr(router_agent, "_last_week", lambda: "Yesterday was the 777th.")
    llm = _ScriptedLLM(_says("You read 777 pages."), _says("No idea."))
    await _agent(llm=llm).run(_text("how much did I read?"), history=[])
    assert llm.seen[0][1].content == "Yesterday was the 777th."
    assert llm.seen[1][-1].content.startswith("777 isn't in the data.")


def test_it_knows_the_totals_without_a_tool():
    [halfway], [finished], [unread] = _reading(), _reading(pages_read=412), _reading(pages_read=0)
    briefing = _briefing(
        reading=[
            halfway,
            finished.model_copy(update={"title": "Emma"}),
            unread.model_copy(update={"title": "Ulysses"}),
        ]
    )
    assert "They track 3 books: 1 in progress, 1 finished, 1 not started." in briefing
    assert "Pages read in all: 472. Most pages read: Emma. Closest to finishing: Book 0." in briefing
    assert "none finished" in _briefing(reading=[halfway])
    assert "Most pages read" not in _briefing(reading=[unread])


def test_a_long_reading_list_is_cut_short():
    briefing = _briefing(reading=_reading(23))
    assert "Book 19" in briefing and "Book 20" not in briefing
    assert "- and 3 more" in briefing


def test_it_knows_when_nothing_is_tracked():
    assert "They aren't tracking any books yet." in _briefing(reading=[])


def test_a_list_on_screen_is_numbered():
    books = [
        {"title": title, "authors": ["A. Author"], "page_count": 200, "google_books_id": f"v{i}"}
        for i, title in enumerate(["Meditations", "Stoicism"], start=1)
    ]
    assert "2. Stoicism by A. Author, 200 pages [id v2]" in ui.on_screen([ui.book_list(books)])


async def test_what_a_turn_did_is_kept_and_shown_to_the_llm_next_time(tool_runs):
    llm = _ScriptedLLM(_calls(LOG), _says("Nice."))
    agent = _agent(llm=llm)
    await agent.run(_text("I read 20 pages of Dune"), history=[])
    [call] = agent.calls
    assert (call["name"], call["args"]) == LOG

    earlier = {"role": "assistant", "content": "Nice.", "tool_calls": agent.calls}
    [asked, result, reply] = _agent()._build_messages([earlier], _text("ok"))[2:-2]
    assert [(made["name"], made["args"]) for made in asked.tool_calls] == [LOG]
    assert result.tool_call_id == asked.tool_calls[0]["id"]
    assert result.content == call["outcome"] and "Logged **20 pages**" in result.content
    assert reply.content == "Nice."


async def test_a_turn_is_remembered_with_the_exact_day(tool_runs):
    name, args = LOG
    agent = _agent(llm=_ScriptedLLM(_calls((name, {**args, "date": "yesterday"})), _says("Nice.")))
    await agent.run(_text("I read 20 pages of Dune yesterday"), history=[])
    yesterday = datetime.now(UTC).date() - timedelta(days=1)
    assert agent.calls[0]["args"]["date"] == str(yesterday)


async def test_the_same_amount_can_be_logged_again_in_a_new_message(tool_runs):
    [name, args] = LOG
    earlier = {
        "role": "assistant",
        "content": "Nice.",
        "tool_calls": [{"name": name, "args": args, "outcome": "Logged."}],
    }
    llm = _ScriptedLLM(_calls(LOG), _says("Logged."))
    await _agent(llm=llm).run(_text("and another 20"), history=[earlier])

    assert tool_runs == [LOG]


def test_an_earlier_reply_that_used_no_tool_adds_nothing_else():
    stored = {"role": "assistant", "content": "Hi!", "ui_payload": ui.composite([ui.text("Hi!")])}
    messages = _agent()._build_messages([stored], _text("and now?"))
    assert [type(m).__name__ for m in messages[2:-1]] == ["AIMessage", "HumanMessage"]


async def test_a_tapped_button_reads_like_what_they_would_have_typed(tool_runs):
    llm = _ScriptedLLM(_says("Nice."))
    await _agent(llm=llm).run(_click(*LOG, label="I read 20 pages of Dune"), history=[])
    [said, *reminders, call, result] = llm.seen[0][-5:]
    assert said.content == "I read 20 pages of Dune"
    assert [m.content for m in reminders] == [LANGUAGE_REMINDER + LATIN_LETTERS, TAP_REMINDER]
    assert call.tool_calls[0]["name"] == "log_reading"
    assert "Logged **20 pages**" in result.content


@pytest.mark.parametrize(
    "reply", ["*Hyperion* is a pilgrimage in space.", "It's a pilgrimage in space."]
)
async def test_talk_about_a_book_on_screen_leads_on_to_it(reply):
    hyperion = make_book(title="Hyperion", google_books_id="v1").model_dump(mode="json")
    shown = ui.composite([ui.book_list([hyperion])])
    earlier = {"role": "assistant", "content": "Try this.", "ui_payload": shown}
    agent = _agent(
        llm=_ScriptedLLM(_says(reply)),
        metadata={"recent_search_results": shown["elements"][0]["books"]},
    )
    result = await agent.run(_text("What's it about?"), history=[earlier])
    track = result["suggestions"][0]
    assert track["label"] == "Track Hyperion"
    assert track["payload"]["google_books_id"] == "v1"


async def test_a_result_without_suggestions_gets_them_from_the_reply(play):
    play({**_tool_result(ui.text("Nothing was saved.")), "suggestions": []})
    llm = _ScriptedLLM(_calls(LOG), _says("*Emma* is a treat."))
    result = await _agent(llm=llm).run(_text("I want to read Emma"), history=[])
    assert result["suggestions"][0]["label"] == "Track Emma"


@pytest.mark.parametrize("message, letters", [
    ("मैंने ड्यून के 15 पन्ने पढ़े", ""),
    ("मैंने Dune के 15 पन्ने पढ़े", ""),
    ("30 👍", ""),
    ("aaj maine Dune ke 15 pages padhe 📚", LATIN_LETTERS),
    ("¿Qué leo después de “Rayuela”?", LATIN_LETTERS),
])
def test_every_message_sets_the_language_and_letters_of_its_reply(message, letters):
    typed = _agent()._build_messages([], _text(message))
    assert typed[-1].content == LANGUAGE_REMINDER + letters


def test_a_tap_without_a_name_is_told_by_its_action():
    tapped = _agent()._build_messages([], _click("show_progress", {}))
    assert tapped[-3].content == "[Action: show_progress]"


async def test_a_question_about_a_book_leads_to_that_book(play):
    play(_tool_result(ui.text("Your books:"), in_words=True))
    llm = _ScriptedLLM(_calls(LOG), _says("No, *Emma* isn't one of them."))
    result = await _agent(llm=llm).run(_text("do I have Emma?"), history=[])
    assert result["suggestions"][0]["label"] == "Track Emma"


async def test_what_they_may_say_next_is_written_below_the_reply(tool_runs):
    parts = ["Nice.  ", "\n\n> Is *Dune* ", "long?\n>  Show my progress\n", "Bye!"]
    events = []
    llm = _ScriptedLLM(_calls(LOG), [AIMessageChunk(content=part) for part in parts])
    agent = _streaming_agent(llm, events)
    result = await agent.run(_text("I read 20 pages of Dune"), history=[])

    assert _typed(events) == ui.spoken(result["response"]["elements"]) == "Nice."
    assert result["suggestions"] == ["Is Dune long?", "Show my progress"]


async def test_talk_leads_on_to_what_they_may_say_next():
    llm = _ScriptedLLM(_says("It's a slow burn.\n\n> Is it worth it?"))
    agent = _agent(llm=llm, reading=_reading())
    result = await agent.run(_text("is Dune hard to read?"), history=[])
    assert "Is it worth it?" in result["suggestions"]


async def test_the_llm_can_reuse_a_ready_made_suggestion(tool_runs):
    llm = _ScriptedLLM(_calls(LOG), _says("Nice."))
    agent = _agent(llm=llm)
    await agent.run(_text("I read 20 pages of Dune"), history=[])
    assert llm.seen[1][-1].content.endswith("\nReady-made next messages: Show my progress")
    assert "Ready-made" not in agent.calls[0]["outcome"]


async def test_a_suggested_book_comes_with_questions_about_it(play):
    play(_suggested(next_messages=["Is it part of a series?"]))
    result = await _agent(llm=_ScriptedLLM(_calls(SUGGEST))).run(_text("what next?"), history=[])
    assert result["suggestions"] == ["Is it part of a series?"]


def _question() -> dict:
    return _tool_result(ui.text("How many pages?"), asks=True, suggestions=["20 pages"])


async def test_a_tap_that_needs_an_answer_asks_for_it_without_the_llm(play):
    play(_question())
    agent = _agent()
    result = await agent.run(_click("log_reading", {"book_title": "Dune"}), history=[])

    assert agent.llm.used is False
    assert ui.spoken(result["response"]["elements"]) == "How many pages?"
    assert result["suggestions"] == ["20 pages"]


@pytest.mark.parametrize(
    "reply, offered",
    [("How many did you read?\n> Is it long?", True), ("Okay, never mind.\n> Is it long?", False)],
)
async def test_answers_are_offered_only_to_a_question(play, reply, offered):
    play(_question())
    llm = _ScriptedLLM(_calls(LOG), _says(reply))
    result = await _agent(llm=llm).run(_text("I read some Dune"), history=[])
    assert (result["suggestions"] == ["20 pages"]) is offered
    assert ("Is it long?" in result["suggestions"]) is not offered


async def test_suggestions_can_wait_for_the_reply(play):
    play({**_tool_result(ui.text("Found two.")), "suggestions": lambda reply: [reply]})
    llm = _ScriptedLLM(_calls(LOG), _says("*Emma* is the one."))
    result = await _agent(llm=llm).run(_text("find emma"), history=[])
    assert result["suggestions"] == ["*Emma* is the one."]
