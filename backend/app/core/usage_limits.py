"""Caps on the requests that can spend LLM or Google Books quota.

Each charge commits in its own transaction before the work starts, so a turn
that fails and rolls back still counts: the LLM call was paid for either way.
A limit of 0 turns that cap off, which is the default for local development.
"""

import hashlib
from datetime import UTC, datetime
from uuid import UUID

from fastapi import Depends
from sqlalchemy import text

from app.config.settings import settings
from app.core.dependencies import get_current_user
from app.core.exceptions import DemoLimitError, UsageLimitError
from app.database import async_engine
from app.schemas.models import User

_MONTH = "requests:month"
_MIDNIGHT_UTC = "5:30 AM IST"

# One atomic statement: no row comes back once the counter is at its limit, so
# concurrent requests can't slip past it.
_CHARGE = text(
    """
    INSERT INTO usage_counters (day, scope, count) VALUES (:day, :scope, 1)
    ON CONFLICT (day, scope) DO UPDATE SET count = usage_counters.count + 1
        WHERE usage_counters.count < :limit
    RETURNING count
    """
)
_USED = text("SELECT count FROM usage_counters WHERE day = :day AND scope = :scope")


async def _charge(limits: list[tuple[str, int, UsageLimitError]]) -> None:
    active = [entry for entry in limits if entry[1] > 0]
    if not active:
        return
    today = datetime.now(UTC).date()
    # Raising inside the block rolls back every counter, so a request refused by
    # one cap doesn't use up another.
    async with async_engine.begin() as conn:
        for scope, limit, error in active:
            day = today.replace(day=1) if scope == _MONTH else today
            params = {"day": day, "scope": scope, "limit": limit}
            if (await conn.execute(_CHARGE, params)).first() is None:
                raise error


async def charge_request(user: User) -> None:
    await _charge(
        [
            _own_limit(user),
            (
                "requests",
                settings.daily_requests_total,
                UsageLimitError(
                    "ReadLedger has reached its limit for today. "
                    f"It resets at {_MIDNIGHT_UTC}."
                ),
            ),
            (
                _MONTH,
                settings.monthly_requests_total,
                UsageLimitError(
                    "ReadLedger has reached its limit for this month. "
                    "It's back on the 1st."
                ),
            ),
        ]
    )


def _own_limit(user: User) -> tuple[str, int, UsageLimitError]:
    scope = f"user:{user.usage_id}"
    with_account = settings.daily_requests_per_user
    if user.is_guest:
        limit = settings.daily_requests_per_guest
        return scope, limit, _demo_limit(f"That's all {limit} demo messages.")
    return (
        scope,
        with_account,
        UsageLimitError(
            f"You've used all {with_account} messages for today. "
            f"They reset at {_MIDNIGHT_UTC}."
        ),
    )


def _demo_limit(reached: str) -> DemoLimitError:
    with_account = settings.daily_requests_per_user
    return DemoLimitError(
        f"{reached} Create a free account to unlock {with_account} a day."
    )


async def charge_signup() -> None:
    await _charge(
        [
            (
                "signups",
                settings.daily_signups_total,
                UsageLimitError(
                    "Sign-ups are full for today. Please try again tomorrow."
                ),
            )
        ]
    )


async def charge_code(email: str) -> None:
    address = hashlib.sha256(email.encode()).hexdigest()
    await _charge(
        [
            (
                f"codes:{address}",
                settings.daily_codes_per_email,
                UsageLimitError(
                    "We can't send more codes to this email today. "
                    "Please try again tomorrow."
                ),
            ),
            (
                "codes",
                settings.daily_codes_total,
                UsageLimitError(
                    "ReadLedger can't send more codes today. "
                    "Please try again tomorrow, or try the demo."
                ),
            ),
        ]
    )


async def charge_demo(browser_id: UUID) -> None:
    limit = settings.daily_requests_per_guest
    if limit and await _used_today(f"user:{browser_id.hex}") >= limit:
        raise _demo_limit(f"You've used all {limit} demo messages for today.")
    await _charge(
        [
            (
                "demos",
                settings.daily_demos_total,
                UsageLimitError(
                    "The demo is full for today. "
                    "Please try again tomorrow, or register."
                ),
            )
        ]
    )


async def _used_today(scope: str) -> int:
    params = {"day": datetime.now(UTC).date(), "scope": scope}
    async with async_engine.connect() as conn:
        return await conn.scalar(_USED, params) or 0


async def charge_current_user(
    current_user: User = Depends(get_current_user),
) -> None:
    await charge_request(current_user)
