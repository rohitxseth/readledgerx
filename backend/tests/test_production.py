"""Behaviour that matters only once the app is public: caps, sizes, config."""

from contextlib import asynccontextmanager
from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.chat import ui
from app.config import llm_config
from app.config.settings import Settings, settings
from app.core import usage_limits
from app.core.dependencies import get_current_user
from app.core.exceptions import DemoLimitError, UsageLimitError
from app.domain.mappers import BookMapper
from app.main import Frontend, app
from app.routers import chat as chat_router
from app.schemas.chat import MAX_MESSAGE_CHARS, ChatRequest
from tests.conftest import make_user

USER = make_user()
BROWSER = uuid4()
GUEST, NEXT_GUEST = (
    make_user(email=f"{BROWSER.hex}+{n}@guest.readledger.in") for n in (1, 2)
)
SECRET = "x" * 40


class _Counters:
    """Applies the same rule as the real upsert, with rollback on error."""

    def __init__(self):
        self.counts: dict[str, int] = {}
        self.days = {}

    @asynccontextmanager
    async def begin(self):
        before = dict(self.counts)
        try:
            yield self
        except Exception:
            self.counts = before
            raise

    connect = begin

    async def scalar(self, _stmt, params):
        return self.counts.get(params["scope"])

    async def execute(self, _stmt, params):
        used = self.counts.get(params["scope"], 0)
        self.days[params["scope"]] = params["day"]
        allowed = used < params["limit"]
        if allowed:
            self.counts[params["scope"]] = used + 1

        class _Result:
            def first(self):
                return (used + 1,) if allowed else None

        return _Result()


@pytest.fixture
def counters(monkeypatch):
    fake = _Counters()
    monkeypatch.setattr(usage_limits, "async_engine", fake)
    monkeypatch.setattr(settings, "daily_requests_per_guest", 1)
    monkeypatch.setattr(settings, "daily_requests_per_user", 2)
    monkeypatch.setattr(settings, "daily_requests_total", 3)
    monkeypatch.setattr(settings, "daily_demos_total", 5)
    return fake


async def test_a_user_is_stopped_at_their_own_cap(counters):
    await usage_limits.charge_request(USER)
    await usage_limits.charge_request(USER)
    with pytest.raises(UsageLimitError) as refused:
        await usage_limits.charge_request(USER)
    assert refused.value.message == (
        "You've used all 2 messages for today. They reset at 5:30 AM IST."
    )
    assert not isinstance(refused.value, DemoLimitError)
    assert counters.counts["requests"] == 2


async def test_a_guest_has_a_cap_of_their_own_and_is_invited_to_sign_up(counters):
    await usage_limits.charge_request(GUEST)
    with pytest.raises(DemoLimitError) as refused:
        await usage_limits.charge_request(GUEST)
    assert refused.value.message == (
        "That's all 1 demo messages. Create a free account to unlock 2 a day."
    )
    assert counters.counts["requests"] == 1


async def test_restarting_the_demo_brings_no_new_messages(counters):
    await usage_limits.charge_demo(BROWSER)
    await usage_limits.charge_request(GUEST)
    with pytest.raises(DemoLimitError, match="That's all 1 demo messages"):
        await usage_limits.charge_request(NEXT_GUEST)

    with pytest.raises(DemoLimitError) as refused:
        await usage_limits.charge_demo(BROWSER)
    assert refused.value.message == (
        "You've used all 1 demo messages for today. "
        "Create a free account to unlock 2 a day."
    )
    assert counters.counts["demos"] == 1


async def test_a_demo_can_be_restarted_while_messages_are_left(counters, monkeypatch):
    monkeypatch.setattr(settings, "daily_requests_per_guest", 2)
    await usage_limits.charge_request(GUEST)
    await usage_limits.charge_demo(BROWSER)
    await usage_limits.charge_request(NEXT_GUEST)
    with pytest.raises(DemoLimitError):
        await usage_limits.charge_demo(BROWSER)
    await usage_limits.charge_demo(uuid4())


async def test_without_a_message_cap_the_demo_always_starts(counters, monkeypatch):
    monkeypatch.setattr(settings, "daily_requests_per_guest", 0)
    counters.counts[f"user:{BROWSER.hex}"] = 1000
    await usage_limits.charge_demo(BROWSER)
    assert counters.counts["demos"] == 1


async def test_the_monthly_cap_counts_from_the_first_and_stops_everyone(
    counters, monkeypatch
):
    monkeypatch.setattr(settings, "monthly_requests_total", 2)
    for user in (USER, GUEST):
        await usage_limits.charge_request(user)
    with pytest.raises(UsageLimitError, match="limit for this month") as refused:
        await usage_limits.charge_request(USER)
    assert not isinstance(refused.value, DemoLimitError)
    assert counters.days["requests:month"] == datetime.now(UTC).date().replace(day=1)
    assert counters.counts[f"user:{USER.id}"] == 1


async def test_the_total_cap_stops_everyone_without_charging_the_user(counters):
    other = make_user()
    for user in (USER, USER, other):
        await usage_limits.charge_request(user)
    with pytest.raises(UsageLimitError, match="limit for today"):
        await usage_limits.charge_request(other)
    assert counters.counts[f"user:{other.id}"] == 1


async def test_codes_are_capped_per_email_and_in_total(counters, monkeypatch):
    monkeypatch.setattr(settings, "daily_codes_per_email", 2)
    monkeypatch.setattr(settings, "daily_codes_total", 3)
    for email in ("a@example.com", "a@example.com", "b@example.com"):
        await usage_limits.charge_code(email)

    with pytest.raises(UsageLimitError, match="to this email today"):
        await usage_limits.charge_code("a@example.com")
    with pytest.raises(UsageLimitError, match="or try the demo"):
        await usage_limits.charge_code("c@example.com")
    assert counters.counts["codes"] == 3
    assert not any("example.com" in scope for scope in counters.counts)


async def test_rest_returns_429_over_the_cap(counters):
    counters.counts[f"user:{USER.id}"] = 2
    app.dependency_overrides = {get_current_user: lambda: USER}
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            r = await client.get("/books/search", params={"q": "dune"})
    finally:
        app.dependency_overrides = {}
    assert r.status_code == 429


@pytest.mark.parametrize(
    ("user", "suggestions"), [(USER, None), (GUEST, [ui.SIGN_UP])]
)
def test_chat_explains_the_cap_and_never_starts_the_turn(
    user, suggestions, counters, monkeypatch
):
    async def authenticate(token):
        return user

    async def turn(*args):
        pytest.fail("the turn ran although the user was over the cap")

    monkeypatch.setattr(chat_router, "_authenticate", authenticate)
    monkeypatch.setattr(chat_router, "process_message", turn)
    counters.counts[f"user:{user.usage_id}"] = 2
    with TestClient(app).websocket_connect("/chat/ws") as ws:
        ws.send_json({"type": "auth", "token": "good"})
        ws.receive_json()
        ws.send_json({"type": "message", "message": "hi"})
        frame = ws.receive_json()
    assert frame["type"] == "error"
    assert frame["element"]["elements"][0]["style"] == "default"
    assert frame["suggestions"] == suggestions


def test_oversized_input_is_rejected_before_it_reaches_the_llm():
    with pytest.raises(ValidationError):
        ChatRequest(message="x" * (MAX_MESSAGE_CHARS + 1))
    with pytest.raises(ValidationError):
        ChatRequest(action_data={"action": "log", "payload": {"a": "x" * 3000}})


def test_a_neon_url_is_converted_for_asyncpg():
    url = "postgresql://u:p%40ss@db.neon.tech/app?sslmode=require&channel_binding=require"
    assert (
        Settings(jwt_secret_key=SECRET, database_url=url).database_url
        == "postgresql+asyncpg://u:p%40ss@db.neon.tech/app?ssl=require"
    )


@pytest.mark.parametrize("secret", ["", "changeme", " " * 40, "replace-with-a-random-32-byte-string"])
def test_the_server_refuses_a_secret_anyone_could_guess(secret):
    with pytest.raises(ValidationError, match="at least 32 characters"):
        Settings(jwt_secret_key=secret)


def test_openai_gets_reasoning_effort_instead_of_temperature(monkeypatch):
    monkeypatch.setattr(settings, "openai_api_key", "sk-test")
    llm_config.get_langchain_llm.cache_clear()
    try:
        llm = llm_config.get_langchain_llm()
    finally:
        llm_config.get_langchain_llm.cache_clear()
    assert llm.reasoning_effort == "none"
    assert llm.temperature is None


def test_cover_images_use_https():
    data = {
        "id": "v",
        "volumeInfo": {"imageLinks": {"thumbnail": "http://books.google.com/x"}},
    }
    assert BookMapper.from_google_books(data, USER.id).thumbnail_url == (
        "https://books.google.com/x"
    )


def test_browsers_recheck_every_file_without_a_hashed_name(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("ReadLedger")
    (tmp_path / "assets" / "index-Ab12.js").write_text("1")
    site = TestClient(Frontend(directory=tmp_path, html=True))

    page = site.get("/")
    again = site.get("/", headers={"If-None-Match": page.headers["etag"]})

    assert page.headers["cache-control"] == again.headers["cache-control"] == "no-cache"
    assert again.status_code == 304
    assert "immutable" in site.get("/assets/index-Ab12.js").headers["cache-control"]


def test_an_unknown_address_opens_the_app_in_a_browser_only(tmp_path):
    (tmp_path / "index.html").write_text("the app")
    site = TestClient(Frontend(directory=tmp_path, html=True), raise_server_exceptions=False)
    browser = {"Accept": "text/html,application/xhtml+xml,*/*;q=0.8"}

    page = site.get("/about", headers=browser)
    again = site.get("/about", headers={**browser, "If-None-Match": page.headers["etag"]})

    assert (page.status_code, page.text) == (404, "the app")
    assert again.status_code == 304
    assert site.get("/missing.js").text != "the app"


def test_pages_cannot_be_framed_or_load_scripts_from_elsewhere(tmp_path):
    (tmp_path / "index.html").write_text("the app")
    headers = TestClient(Frontend(directory=tmp_path, html=True)).get("/").headers

    assert "default-src 'self'" in headers["content-security-policy"]
    assert headers["x-frame-options"] == "DENY"


@pytest.mark.parametrize("message", ["", "   "])
def test_an_empty_message_is_rejected(message):
    with pytest.raises(ValidationError, match="can't be empty"):
        ChatRequest(message=message)
