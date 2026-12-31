"""Daily caps on the requests that can spend LLM or Google Books quota.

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
from app.core.exceptions import UsageLimitError
from app.database import async_engine
from app.schemas.models import User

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


async def _charge(limits: list[tuple[str, int, str]]) -> None:
    active = [entry for entry in limits if entry[1] > 0]
    if not active:
        return
    today = datetime.now(UTC).date()
    # Raising inside the block rolls back every counter, so a request refused by
    # one cap doesn't use up another.
    async with async_engine.begin() as conn:
        for scope, limit, message in active:
            params = {"day": today, "scope": scope, "limit": limit}
            if (await conn.execute(_CHARGE, params)).first() is None:
                raise UsageLimitError(message)


async def charge_request(user_id: UUID) -> None:
    await _charge(
        [
            (
                f"user:{user_id}",
                settings.daily_requests_per_user,
                "You've reached today's message limit. It resets at midnight UTC.",
            ),
            (
                "requests",
                settings.daily_requests_total,
                "ReadLedger has reached its limit for today. "
                "It resets at midnight UTC.",
            ),
        ]
    )


async def charge_signup() -> None:
    await _charge(
        [
            (
                "signups",
                settings.daily_signups_total,
                "Sign-ups are full for today. Please try again tomorrow.",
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
                "We can't send more codes to this email today. "
                "Please try again tomorrow.",
            ),
            (
                "codes",
                settings.daily_codes_total,
                "ReadLedger can't send more codes today. "
                "Please try again tomorrow, or try the demo.",
            ),
        ]
    )


async def charge_demo() -> None:
    await _charge(
        [
            (
                "demos",
                settings.daily_demos_total,
                "The demo is full for today. Please try again tomorrow, or register.",
            )
        ]
    )


async def charge_current_user(
    current_user: User = Depends(get_current_user),
) -> None:
    await charge_request(current_user.id)
