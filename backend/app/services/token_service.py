import hashlib
import hmac
from datetime import UTC, datetime, timedelta

from jose import JWTError, jwt

from app.config.settings import settings


class TokenService:
    def __init__(
        self,
        secret_key: str = settings.jwt_secret_key,
        algorithm: str = settings.algorithm,
        default_expiry_minutes: int = 60 * 24 * 7,
    ):
        self._secret_key = secret_key
        self._algorithm = algorithm
        self._default_expiry_minutes = default_expiry_minutes

    def create_token(self, data: dict, expires_delta: timedelta | None = None) -> str:
        expire = datetime.now(UTC) + (
            expires_delta or timedelta(minutes=self._default_expiry_minutes)
        )
        return jwt.encode(
            {**data, "exp": expire}, self._secret_key, algorithm=self._algorithm
        )

    def digest(self, value: str) -> str:
        return hmac.new(
            self._secret_key.encode(), value.encode(), hashlib.sha256
        ).hexdigest()

    def decode_token(self, token: str) -> dict | None:
        try:
            return jwt.decode(token, self._secret_key, algorithms=[self._algorithm])
        except JWTError:
            return None
