import hmac
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

from app.interfaces.client_interfaces import IEmailClient
from app.interfaces.repository_interfaces import ILoginCodeRepository
from app.schemas.models import LoginCode
from app.services.token_service import LOGIN_LIFETIME, TokenService

CODE_LIFETIME = timedelta(minutes=10)
RESEND_AFTER = timedelta(minutes=1)
MAX_WRONG_GUESSES = 5


class AuthService:
    def __init__(
        self,
        codes: ILoginCodeRepository,
        email_client: IEmailClient,
        token_service: TokenService,
    ):
        self._codes = codes
        self._email_client = email_client
        self._token_service = token_service

    async def has_fresh_code(self, email: str) -> bool:
        return await self._usable_code(email, RESEND_AFTER) is not None

    async def send_code(self, email: str) -> None:
        now = datetime.now(UTC)
        code = f"{secrets.randbelow(10**6):06}"
        await self._codes.delete_sent_before(now - CODE_LIFETIME)
        await self._codes.save(
            email, LoginCode(code_hash=self._hash(email, code), sent_at=now)
        )
        await self._email_client.send_login_code(email, code)

    async def check_code(self, email: str, code: str) -> bool:
        sent = await self._usable_code(email, CODE_LIFETIME)
        if sent is None:
            return False
        if hmac.compare_digest(sent.code_hash, self._hash(email, code)):
            return True
        await self._codes.add_wrong_guess(email)
        return False

    async def discard_code(self, email: str) -> None:
        await self._codes.delete(email)

    def create_access_token(
        self, user_id: UUID, lifetime: timedelta = LOGIN_LIFETIME
    ) -> str:
        return self._token_service.create_token(user_id, lifetime)

    async def _usable_code(self, email: str, max_age: timedelta) -> LoginCode | None:
        sent = await self._codes.get(email)
        if (
            sent is None
            or sent.wrong_guesses >= MAX_WRONG_GUESSES
            or datetime.now(UTC) - sent.sent_at >= max_age
        ):
            return None
        return sent

    def _hash(self, email: str, code: str) -> str:
        return self._token_service.digest(f"{email}:{code}")
