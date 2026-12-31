import hashlib
import hmac
from datetime import UTC, datetime, timedelta
from uuid import UUID

from jose import JWTError, jwt

from app.config.settings import settings

ALGORITHM = "HS256"
LOGIN_LIFETIME = timedelta(days=7)


class TokenService:
    def __init__(self, secret_key: str = settings.jwt_secret_key):
        self._secret_key = secret_key

    def create_token(self, user_id: UUID, lifetime: timedelta = LOGIN_LIFETIME) -> str:
        claims = {"sub": str(user_id), "exp": datetime.now(UTC) + lifetime}
        return jwt.encode(claims, self._secret_key, algorithm=ALGORITHM)

    def digest(self, value: str) -> str:
        return hmac.new(
            self._secret_key.encode(), value.encode(), hashlib.sha256
        ).hexdigest()

    def decode_token(self, token: str) -> dict | None:
        try:
            return jwt.decode(token, self._secret_key, algorithms=[ALGORITHM])
        except JWTError:
            return None
