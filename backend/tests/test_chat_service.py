"""
The chat turn's storage and its single failure boundary.

Covers the fixes for JSON being double-encoded into JSONB columns, storage
errors being swallowed (with a made-up message id in their place), and the
WebSocket reporting a failed turn as a proper error element.
"""

import asyncio
import json
import uuid
from contextlib import asynccontextmanager

import pytest
from langchain_core.messages import AIMessageChunk, SystemMessage
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql
from starlette.testclient import TestClient

from app.chat import chat_service, session_manager, ui
from app.main import app
from app.routers import chat as chat_router
from app.schemas.chat import ChatRequest
from app.services.reading_service import ReadingService
from tests.conftest import FakeBookRepository, FakeReadingRepository, make_user

USER = make_user()


async def _ignore(frame):
    pass


async def _say(message: str, send=_ignore) -> dict:
    return await chat_service.process_message(ChatRequest(message=message), USER, None, send)


class _Result:
    def __init__(self, row=None):
        self._row = row

    def scalar_one(self):
        return self._row["id"]

    def one(self):
        return _Row(self._row)

    def first(self):
        return _Row(self._row) if self._row else None


class _Row:
    def __init__(self, mapping):
        self._mapping = mapping


class _RecordingConn:
    """Captures the bound parameters of every statement it is given."""

    def __init__(self, row=None):
        self.params: list[dict] = []
        self._row = row

    async def execute(self, stmt):
        self.params.append(stmt.compile(dialect=postgresql.dialect()).params)
        return _Result(self._row)


# ---------------------------------------------------------------------------
# JSONB columns receive objects, not JSON-encoded strings
# ---------------------------------------------------------------------------


async def test_ui_payload_is_stored_as_an_object():
    conn = _RecordingConn(row={"id": uuid.uuid4()})
    payload = {"type": "composite", "elements": [{"type": "text", "content": "Hi"}]}

    await session_manager.add_message(
        conn, uuid.uuid4(), "assistant", "Hi", ui_payload=payload
    )

    assert conn.params[0]["ui_payload"] == payload


async def test_tool_calls_are_stored_as_a_list():
    conn = _RecordingConn(row={"id": uuid.uuid4()})
    calls = [{"name": "undo_last_log", "args": {}, "outcome": "Undone."}]

    await session_manager.add_message(
        conn, uuid.uuid4(), "assistant", "Undone.", tool_calls=calls
    )

    assert conn.params[0]["tool_calls"] == calls


async def test_new_session_metadata_is_stored_as_an_object():
    row = {"id": uuid.uuid4(), "user_id": USER.id, "metadata": {}}
    conn = _RecordingConn(row=row)

    await session_manager.create_session(conn, USER.id)

    assert conn.params[0]["metadata"] == {}


async def test_add_message_returns_the_stored_id():
    message_id = uuid.uuid4()
    conn = _RecordingConn(row={"id": message_id})

    assert await session_manager.add_message(conn, uuid.uuid4(), "user", "hi") == str(
        message_id
    )


# ---------------------------------------------------------------------------
# Storage failures propagate instead of being swallowed
# ---------------------------------------------------------------------------


@pytest.fixture
def stored_turn(monkeypatch):
    """Point process_message at in-memory session storage."""
    session = {"id": uuid.uuid4(), "user_id": USER.id, "metadata": {}}
    saved: list[dict] = []

    async def create_session(conn, user_id):
        return session

    async def save_metadata(conn, session_id, metadata):
        session["metadata"] = metadata

    async def add_message(conn, session_id, role, content, ui_payload=None, tool_calls=None):
        saved.append(
            {
                "role": role,
                "content": content,
                "ui_payload": ui_payload,
                "tool_calls": tool_calls,
            }
        )
        return f"msg-{len(saved)}"

    async def get_conversation_history(conn, session_id):
        return [dict(m) for m in saved]

    monkeypatch.setattr(chat_service, "create_session", create_session)
    monkeypatch.setattr(chat_service, "save_metadata", save_metadata)
    monkeypatch.setattr(chat_service, "add_message", add_message)
    monkeypatch.setattr(
        chat_service, "get_conversation_history", get_conversation_history
    )
    monkeypatch.setattr(
        chat_service,
        "get_reading_service",
        lambda conn: ReadingService(FakeReadingRepository(), FakeBookRepository()),
    )
    return saved


async def test_the_reply_carries_the_real_message_id(stored_turn):
    reply = await _say("help")

    assert reply["message_id"] == "msg-2"  # the assistant row, not a generated uuid
    assert [m["role"] for m in stored_turn] == ["user", "assistant"]


async def test_the_stored_reply_is_what_was_said(stored_turn, monkeypatch):
    monkeypatch.setattr(chat_service, "get_llm", lambda: _RecordingLLM())
    await _say("hi")

    assert stored_turn[1]["content"] == "Sure."
    assert stored_turn[1]["ui_payload"]["elements"][0]["content"] == "Sure."


async def test_what_a_reply_did_is_stored_with_it(stored_turn, monkeypatch):
    calls = [{"name": "undo_last_log", "args": {}, "outcome": "Undone."}]

    async def run(self, request, history):
        self.calls += calls
        return {
            "response": ui.composite([ui.text("Undone.")]),
            "suggestions": [],
        }

    monkeypatch.setattr(chat_service.RouterAgent, "run", run)
    await _say("undo")

    assert [m["tool_calls"] for m in stored_turn] == [None, calls]


async def test_a_turn_knows_what_was_logged_last(stored_turn, monkeypatch):
    seen = []

    async def run(self, request, history):
        seen.append(self.context["last_log"])
        for name, args in [("log_reading", {"pages": 20}), ("show_progress", {})]:
            self.calls.append({"name": name, "args": args, "outcome": "Done."})
        return {
            "response": ui.composite([]),
            "suggestions": [],
        }

    monkeypatch.setattr(chat_service.RouterAgent, "run", run)
    for _ in range(2):
        await _say("20 pages")

    assert seen == [{}, {"name": "log_reading", "args": {"pages": 20}, "outcome": "Done."}]


def test_an_undone_entry_is_no_longer_the_last_one():
    log = {"name": "log_reading", "args": {"pages": 20}, "outcome": "Logged."}
    undo = {"name": "undo_last_log", "args": {}, "outcome": "Undone."}

    added = {"name": "start_tracking", "args": {"book_title": "Emma"}, "outcome": "Added."}

    assert chat_service._last_log([{"tool_calls": [log]}, {"tool_calls": None}]) == log
    assert chat_service._last_log([{"tool_calls": [log]}, {"tool_calls": [added]}]) == added
    assert chat_service._last_log([{"tool_calls": [log]}, {"tool_calls": [undo]}]) == {"failed": True}


async def test_a_tapped_button_is_kept_by_its_name(stored_turn):
    def tap(label):
        return ChatRequest(message=label, action_data={"action": "show_progress"})

    for label in ("Show my progress", ""):
        await chat_service.process_message(tap(label), USER, None, _ignore)

    said = [m["content"] for m in stored_turn if m["role"] == "user"]
    assert said == ["Show my progress", "[Action: show_progress]"]


async def test_a_reply_comes_with_a_handful_of_suggestions(stored_turn, monkeypatch):
    async def run(self, request, history):
        return {"response": ui.composite([]), "suggestions": list("abcdefghij")}

    monkeypatch.setattr(chat_service.RouterAgent, "run", run)
    assert (await _say("hi"))["suggestions"] == list("abcdefgh")


async def test_what_a_tool_remembers_reaches_the_next_turn(stored_turn, monkeypatch):
    seen = []

    async def run(self, request, history):
        seen.append(dict(self.context["metadata"]))
        self.context["metadata"]["recent_search_results"] = [1]
        return {"response": ui.composite([]), "suggestions": []}

    monkeypatch.setattr(chat_service.RouterAgent, "run", run)
    for _ in range(2):
        await _say("books about sand")

    assert seen == [{}, {"recent_search_results": [1]}]


async def test_text_and_cards_stream_as_different_frames(stored_turn, monkeypatch):
    sent = []

    async def run(self, request, history):
        for element in [{"type": "text_chunk", "content": "Hm"}, {"type": "text_restart"}, ui.book_list([])]:
            await self._stream(element)
        return {"response": ui.composite([]), "suggestions": []}

    async def send(frame):
        sent.append({key: value for key, value in frame.items() if key != "session_id"})

    monkeypatch.setattr(chat_service.RouterAgent, "run", run)
    await _say("hi", send)

    assert sent[:3] == [
        {"type": "text_chunk", "content": "Hm"},
        {"type": "text_restart"},
        {"type": "element", "element": {"type": "book_list", "books": []}},
    ]


async def test_a_storage_failure_fails_the_turn(stored_turn, monkeypatch):
    async def add_message(*args, **kwargs):
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(chat_service, "add_message", add_message)
    with pytest.raises(RuntimeError, match="database unavailable"):
        await _say("help")


# ---------------------------------------------------------------------------
# The LLM sees the newest history, and the current message once
# ---------------------------------------------------------------------------


class _QueryConn:
    """Keeps the statement it is given and returns rows in the order supplied."""

    def __init__(self, rows):
        self.statement = None
        self._rows = rows

    async def execute(self, stmt):
        self.statement = stmt
        return [_Row(row) for row in self._rows]


async def test_history_is_the_newest_messages_oldest_first():
    # What the database returns for ORDER BY created_at DESC LIMIT 3 over m1..m5.
    conn = _QueryConn([{"content": f"m{i}"} for i in (5, 4, 3)])

    history = await session_manager.get_conversation_history(
        conn, uuid.uuid4(), limit=3
    )

    compiled = conn.statement.compile(dialect=postgresql.dialect())
    assert "ORDER BY chat_messages.created_at DESC" in str(compiled)
    assert 3 in compiled.params.values()
    assert [m["content"] for m in history] == ["m3", "m4", "m5"]


class _RecordingLLM:
    """Answers every call with plain text and keeps the messages it was sent."""

    def __init__(self):
        self.calls: list[list] = []

    def bind_tools(self, tools):
        return self

    async def astream(self, messages):
        self.calls.append(messages)
        yield AIMessageChunk(content="Sure.")


def _transcript(messages) -> list[tuple[str, str]]:
    return [
        (type(m).__name__, m.content)
        for m in messages
        if not isinstance(m, SystemMessage)
    ]


async def test_the_current_message_reaches_the_llm_once(stored_turn, monkeypatch):
    llm = _RecordingLLM()
    monkeypatch.setattr(chat_service, "get_llm", lambda: llm)

    await _say("log 20 pages of Dune")

    assert _transcript(llm.calls[0]) == [("HumanMessage", "log 20 pages of Dune")]


async def test_earlier_turns_come_before_the_current_message(stored_turn, monkeypatch):
    llm = _RecordingLLM()
    monkeypatch.setattr(chat_service, "get_llm", lambda: llm)

    await _say("log 20 pages of Dune")
    await _say("undo that")

    assert _transcript(llm.calls[1]) == [
        ("HumanMessage", "log 20 pages of Dune"),
        ("AIMessage", "Sure."),
        ("HumanMessage", "undo that"),
    ]


def test_a_malformed_session_id_is_rejected_at_the_boundary():
    """Previously a database error on the bad id was swallowed into "new session"."""
    with pytest.raises(ValidationError):
        ChatRequest(session_id="not-a-uuid", message="hi")


# ---------------------------------------------------------------------------
# The router is the one place a failed turn is handled
# ---------------------------------------------------------------------------


@pytest.fixture
def saved(monkeypatch):
    saved = []

    async def authenticate(token):
        return USER if token == "good" else None

    class _Engine:
        @asynccontextmanager
        async def begin(self):
            yield None
            saved.append("turn")

    monkeypatch.setattr(chat_router, "_authenticate", authenticate)
    monkeypatch.setattr(chat_router, "async_engine", _Engine())
    return saved


@pytest.fixture
def ws(saved):
    with TestClient(app).websocket_connect("/chat/ws") as socket:
        socket.send_json({"type": "auth", "token": "good"})
        assert socket.receive_json()["type"] == "auth_ok"
        yield socket


def test_a_failed_turn_sends_an_error_element_and_keeps_the_socket_open(
    ws, monkeypatch
):
    async def failing_turn(body, user, conn, send_fn=None):
        raise RuntimeError("connection reset by database")

    monkeypatch.setattr(chat_router, "process_message", failing_turn)
    ws.send_json({"type": "message", "message": "log 20 pages of Dune"})
    frame = ws.receive_json()

    assert frame["type"] == "error"
    assert frame["element"] == {
        "type": "composite",
        "elements": [
            {
                "type": "text",
                "content": "Something went wrong processing your message.",
                "style": "error",
            }
        ],
    }
    assert "database" not in frame["message"]  # internals stay in the server log

    ws.send_json({"type": "ping"})
    assert ws.receive_json() == {"type": "pong"}


def test_a_successful_turn_streams_through_to_done(ws, monkeypatch):
    monkeypatch.setattr(chat_router, "process_message", _turn)
    ws.send_json({"type": "message", "message": "hi"})
    assert [ws.receive_json() for _ in FRAMES] == FRAMES


FRAMES = [{"type": "text_chunk", "content": "Hello."}, {"type": "done", "session_id": "s1"}]


async def _turn(body, user, conn, send_fn):
    await send_fn(FRAMES[0])
    return {"session_id": "s1"}


def _post(token="good", message="hi"):
    response = TestClient(app).post(
        "/chat/message",
        json={"message": message},
        headers={"Authorization": f"Bearer {token}"},
    )
    frames = [
        json.loads(line.removeprefix("data: "))
        for line in response.text.splitlines()
        if line.startswith("data: ")
    ]
    return response, frames


def test_a_web_request_gets_the_same_frames_as_the_websocket(saved, monkeypatch):
    monkeypatch.setattr(chat_router, "process_message", _turn)
    response, frames = _post()
    assert frames == FRAMES
    assert response.headers["content-type"].startswith("text/event-stream")


def test_a_failed_turn_is_explained_over_a_web_request_too(saved, monkeypatch):
    async def failing_turn(*args):
        raise RuntimeError("connection reset by database")

    monkeypatch.setattr(chat_router, "process_message", failing_turn)
    _, [frame] = _post()
    assert frame["type"] == "error"
    assert "database" not in frame["message"]
    assert saved == []


def test_a_web_request_needs_a_valid_login(saved):
    response, frames = _post(token="expired")
    assert response.status_code == 401
    assert frames == []


async def test_done_is_sent_only_once_the_turn_is_saved(saved, monkeypatch):
    monkeypatch.setattr(chat_router, "process_message", _turn)
    seen = []

    async def send(frame):
        seen.append((frame["type"], list(saved)))

    await chat_router._take_turn(ChatRequest(message="hi"), USER, send)
    assert seen == [("text_chunk", []), ("done", ["turn"])]


async def test_leaving_in_the_middle_of_a_web_request_saves_nothing(saved, monkeypatch):
    async def endless_turn(body, user, conn, send_fn):
        await send_fn(FRAMES[0])
        await asyncio.Event().wait()

    monkeypatch.setattr(chat_router, "process_message", endless_turn)
    reply = chat_router._stream_turn(ChatRequest(message="hi"), USER)
    await anext(reply)
    await reply.aclose()
    await asyncio.sleep(0)
    assert saved == []
    assert all(task is asyncio.current_task() for task in asyncio.all_tasks())
