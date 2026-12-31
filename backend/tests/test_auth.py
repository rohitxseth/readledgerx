"""
Tests for AuthService and TokenService.

These are all pure unit tests — no DB, no HTTP.
"""

from datetime import timedelta

import pytest

from app.services.auth_service import (
    CODE_LIFETIME,
    MAX_WRONG_GUESSES,
    RESEND_AFTER,
    AuthService,
)
from app.services.token_service import TokenService
from tests.conftest import FakeEmailClient, FakeLoginCodeRepository

EMAIL = "reader@example.com"

# ---------------------------------------------------------------------------
# TokenService
# ---------------------------------------------------------------------------

def test_token_round_trip():
    svc = TokenService(secret_key="test-secret", algorithm="HS256")
    token = svc.create_token({"sub": "user-123"})
    payload = svc.decode_token(token)
    assert payload is not None
    assert payload["sub"] == "user-123"


def test_expired_token_returns_none():
    from datetime import timedelta
    svc = TokenService(secret_key="test-secret", algorithm="HS256", default_expiry_minutes=0)
    # create a token that expires in 0 minutes (already expired)
    token = svc.create_token({"sub": "user-123"}, expires_delta=timedelta(seconds=-1))
    assert svc.decode_token(token) is None


def test_tampered_token_returns_none():
    svc = TokenService(secret_key="test-secret", algorithm="HS256")
    token = svc.create_token({"sub": "user-123"})
    tampered = token[:-4] + "XXXX"
    assert svc.decode_token(tampered) is None


def test_wrong_secret_returns_none():
    svc_a = TokenService(secret_key="secret-a", algorithm="HS256")
    svc_b = TokenService(secret_key="secret-b", algorithm="HS256")
    token = svc_a.create_token({"sub": "user-123"})
    assert svc_b.decode_token(token) is None


def test_a_digest_depends_on_the_value_and_the_secret():
    svc_a = TokenService(secret_key="secret-a")
    svc_b = TokenService(secret_key="secret-b")
    digests = {svc_a.digest("1"), svc_a.digest("2"), svc_b.digest("1")}
    assert len(digests) == 3
    assert svc_a.digest("1") == svc_a.digest("1")


# ---------------------------------------------------------------------------
# AuthService
# ---------------------------------------------------------------------------


@pytest.fixture
def auth():
    codes, inbox = FakeLoginCodeRepository(), FakeEmailClient()
    return AuthService(codes, inbox, TokenService()), codes, inbox.codes


def _wrong(code: str) -> str:
    return f"{(int(code) + 1) % 10**6:06}"


async def test_the_emailed_code_works_and_others_do_not(auth):
    service, _, inbox = auth
    await service.send_code(EMAIL)

    assert len(inbox[EMAIL]) == 6 and inbox[EMAIL].isdigit()
    assert await service.check_code(EMAIL, _wrong(inbox[EMAIL])) is False
    assert await service.check_code(EMAIL, inbox[EMAIL]) is True


async def test_a_code_only_works_for_the_email_it_was_sent_to(auth):
    service, codes, inbox = auth
    await service.send_code(EMAIL)
    codes.codes["other@example.com"] = codes.codes[EMAIL]

    assert await service.check_code("other@example.com", inbox[EMAIL]) is False
    assert await service.check_code("stranger@example.com", inbox[EMAIL]) is False


async def test_only_a_keyed_hash_of_the_code_is_stored(auth):
    service, codes, inbox = auth
    await service.send_code(EMAIL)
    other_key = AuthService(codes, FakeEmailClient(), TokenService(secret_key="other"))

    assert inbox[EMAIL] not in codes.codes[EMAIL].model_dump_json()
    assert await other_key.check_code(EMAIL, inbox[EMAIL]) is False


async def test_a_code_expires(auth):
    service, codes, inbox = auth
    await service.send_code(EMAIL)

    codes.codes[EMAIL].sent_at -= CODE_LIFETIME - timedelta(seconds=5)
    assert await service.check_code(EMAIL, inbox[EMAIL]) is True
    codes.codes[EMAIL].sent_at -= timedelta(seconds=5)
    assert await service.check_code(EMAIL, inbox[EMAIL]) is False


async def test_the_right_code_stops_working_after_five_wrong_ones(auth):
    service, _, inbox = auth
    await service.send_code(EMAIL)

    for _ in range(MAX_WRONG_GUESSES - 1):
        await service.check_code(EMAIL, _wrong(inbox[EMAIL]))
    assert await service.check_code(EMAIL, inbox[EMAIL]) is True
    await service.check_code(EMAIL, _wrong(inbox[EMAIL]))
    assert await service.check_code(EMAIL, inbox[EMAIL]) is False


async def test_a_new_code_replaces_the_old_one_and_its_wrong_guesses(auth):
    service, codes, inbox = auth
    await service.send_code(EMAIL)
    old = inbox[EMAIL]
    codes.codes[EMAIL].wrong_guesses = MAX_WRONG_GUESSES
    while inbox[EMAIL] == old:
        await service.send_code(EMAIL)

    assert await service.check_code(EMAIL, old) is False
    assert await service.check_code(EMAIL, inbox[EMAIL]) is True


async def test_a_code_is_fresh_for_a_minute_unless_it_is_used_up(auth):
    service, codes, _ = auth
    assert await service.has_fresh_code(EMAIL) is False
    await service.send_code(EMAIL)
    assert await service.has_fresh_code(EMAIL) is True

    codes.codes[EMAIL].wrong_guesses = MAX_WRONG_GUESSES
    assert await service.has_fresh_code(EMAIL) is False
    codes.codes[EMAIL].wrong_guesses = 0
    codes.codes[EMAIL].sent_at -= RESEND_AFTER
    assert await service.has_fresh_code(EMAIL) is False


async def test_expired_codes_are_cleared_when_the_next_one_is_sent(auth):
    service, codes, _ = auth
    await service.send_code("gone@example.com")
    codes.codes["gone@example.com"].sent_at -= CODE_LIFETIME
    await service.send_code(EMAIL)
    assert set(codes.codes) == {EMAIL}
