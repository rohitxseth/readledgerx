"""
Logging in and registering over HTTP, with the repositories swapped for fakes.
"""

from datetime import UTC, datetime

import httpx
import pytest

from app.core.dependencies import (
    db_connection,
    get_audit_repository,
    get_auth_service,
    get_demo_service,
    get_user_repository,
)
from app.database import get_db
from app.main import app
from app.services.auth_service import MAX_WRONG_GUESSES, RESEND_AFTER, AuthService
from app.services.token_service import TokenService
from tests.conftest import (
    FakeAuditRepository,
    FakeEmailClient,
    FakeLoginCodeRepository,
    FakeUserRepository,
    make_user,
)

EMAIL = "reader@example.com"


class _World:
    def __init__(self):
        self.users = FakeUserRepository()
        self.audit = FakeAuditRepository()
        self.codes = FakeLoginCodeRepository()
        self.email = FakeEmailClient()
        self.transactions: list[str] = []

    async def connection(self):
        try:
            yield None
        except Exception:
            self.transactions.append("rollback")
            raise
        self.transactions.append("commit")

    @property
    def code(self) -> str:
        return self.email.codes[EMAIL]

    @property
    def wrong_code(self) -> str:
        return f"{(int(self.code) + 1) % 10**6:06}"


@pytest.fixture
def world():
    world = _World()

    def auth_service(conn=db_connection):
        return AuthService(world.codes, world.email, TokenService())

    app.dependency_overrides = {
        get_db: world.connection,
        get_auth_service: auth_service,
        get_user_repository: lambda: world.users,
        get_audit_repository: lambda: world.audit,
    }
    yield world
    app.dependency_overrides = {}


async def _post(path: str, **body) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.post(path, json=body)


async def test_a_new_reader_is_asked_for_a_name_and_then_registered(world):
    sent = await _post("/auth/code", email=EMAIL)
    first = await _post("/auth/verify", email=EMAIL, code=world.code)
    assert sent.status_code == 204
    assert first.json() == {"name_needed": True}
    assert world.users.users == {}

    second = await _post("/auth/verify", email=EMAIL, code=world.code, name=" Asha ")
    user = world.users.users[EMAIL]
    assert second.json()["user_name"] == user.name == "Asha"
    assert TokenService().decode_token(second.json()["token"])["sub"] == str(user.id)
    assert world.audit.records == [(user.id, "user_registered", {"email": EMAIL})]


async def test_a_known_reader_only_needs_the_code(world):
    user = make_user(email=EMAIL, name="Asha")
    world.users.users[EMAIL] = user
    await _post("/auth/code", email=EMAIL)
    r = await _post("/auth/verify", email=EMAIL, code=world.code, name="Someone else")

    assert r.json()["user_id"] == str(user.id)
    assert r.json()["user_name"] == user.name == "Asha"
    assert world.audit.records == [(user.id, "user_logged_in", {"email": EMAIL})]


async def test_an_account_from_before_names_is_asked_once(world):
    world.users.users[EMAIL] = make_user(email=EMAIL)
    await _post("/auth/code", email=EMAIL)
    first = await _post("/auth/verify", email=EMAIL, code=world.code)
    await _post("/auth/verify", email=EMAIL, code=world.code, name="Asha")

    await _post("/auth/code", email=EMAIL)
    again = await _post("/auth/verify", email=EMAIL, code=world.code)
    assert first.json() == {"name_needed": True}
    assert again.json()["user_name"] == "Asha"


async def test_a_code_works_once(world):
    world.users.users[EMAIL] = make_user(email=EMAIL, name="Asha")
    await _post("/auth/code", email=EMAIL)
    used = await _post("/auth/verify", email=EMAIL, code=world.code)
    again = await _post("/auth/verify", email=EMAIL, code=world.code)
    assert (used.status_code, again.status_code) == (200, 401)


async def test_wrong_guesses_are_kept_although_the_login_fails(world):
    world.users.users[EMAIL] = make_user(email=EMAIL, name="Asha")
    await _post("/auth/code", email=EMAIL)
    world.transactions.clear()
    for _ in range(MAX_WRONG_GUESSES):
        r = await _post("/auth/verify", email=EMAIL, code=world.wrong_code)
        assert r.status_code == 401
        assert "wrong or has expired" in r.json()["detail"]

    assert world.transactions == ["commit"] * MAX_WRONG_GUESSES
    r = await _post("/auth/verify", email=EMAIL, code=world.code)
    assert r.status_code == 401


async def test_asking_twice_in_a_minute_keeps_the_first_code(world):
    await _post("/auth/code", email=EMAIL)
    first = world.code
    again = await _post("/auth/code", email=EMAIL)
    assert again.status_code == 204
    assert world.code == first

    world.email.codes.clear()
    world.codes.codes[EMAIL].sent_at -= RESEND_AFTER
    await _post("/auth/code", email=EMAIL)
    assert EMAIL in world.email.codes


async def test_the_answer_does_not_reveal_who_has_an_account(world):
    world.users.users[EMAIL] = make_user(email=EMAIL, name="Asha")
    known = await _post("/auth/code", email=EMAIL)
    unknown = await _post("/auth/code", email="stranger@example.com")
    assert (known.status_code, known.content) == (unknown.status_code, unknown.content)


async def test_email_case_does_not_matter(world):
    world.users.users[EMAIL] = make_user(email=EMAIL, name="Asha")
    await _post("/auth/code", email="Reader@Example.COM")
    r = await _post("/auth/verify", email="READER@example.com", code=world.code)
    assert r.json()["user_email"] == EMAIL


@pytest.mark.parametrize(
    "body",
    [
        {"email": "not-an-email", "code": "123456"},
        {"email": EMAIL, "code": "12345"},
        {"email": EMAIL, "code": "１２３４５６"},
        {"email": EMAIL, "code": "123456", "name": "   "},
        {"email": EMAIL, "code": "123456", "name": "x" * 81},
    ],
)
async def test_malformed_input_is_a_422(world, body):
    assert (await _post("/auth/verify", **body)).status_code == 422


async def test_a_failed_audit_write_fails_the_registration(world):
    class BrokenAudit:
        async def record(self, user_id, action, details):
            raise RuntimeError("audit_log unavailable")

    await _post("/auth/code", email=EMAIL)
    world.transactions.clear()
    app.dependency_overrides[get_audit_repository] = BrokenAudit
    with pytest.raises(RuntimeError, match="audit_log unavailable"):
        await _post("/auth/verify", email=EMAIL, code=world.code, name="Asha")
    assert world.transactions == ["rollback"]


class _Guests:
    async def create_guest(self, browser_id):
        return await FakeUserRepository().create("guest@guest.readledger.in", None)


def _minutes_left(response: httpx.Response) -> float:
    claims = TokenService().decode_token(response.json()["token"])
    return (claims["exp"] - datetime.now(UTC).timestamp()) / 60


async def test_a_demo_login_lasts_15_minutes_and_an_account_login_a_week(world):
    app.dependency_overrides[get_demo_service] = _Guests
    demo = await _post("/auth/demo")
    await _post("/auth/code", email=EMAIL)
    account = await _post("/auth/verify", email=EMAIL, code=world.code, name="Asha")

    assert demo.status_code == 201 and account.status_code == 200
    assert _minutes_left(demo) == pytest.approx(15, abs=0.1)
    assert _minutes_left(account) == pytest.approx(7 * 24 * 60, abs=0.1)
