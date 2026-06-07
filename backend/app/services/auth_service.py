from __future__ import annotations

from app.services.password_hasher import IPasswordHasher, BcryptPasswordHasher
from app.services.token_service import TokenService

# Singletons used by the dependency injection layer
_default_hasher: IPasswordHasher = BcryptPasswordHasher()
_default_token_service: TokenService = TokenService()


class AuthService:
    def __init__(
        self,
        hasher: IPasswordHasher = _default_hasher,
        token_service: TokenService = _default_token_service,
    ):
        self._hasher = hasher
        self._token_service = token_service

    def hash_password(self, password: str) -> str:
        return self._hasher.hash(password)

    def verify_password(self, plain: str, hashed: str) -> bool:
        return self._hasher.verify(plain, hashed)

    def create_access_token(self, data: dict) -> str:
        return self._token_service.create_token(data)

    @staticmethod
    def decode_token(token: str) -> dict | None:
        return _default_token_service.decode_token(token)


# ---------------------------------------------------------------------------
# Module-level helpers — kept for backward compatibility with any callers
# that import these directly (e.g. routers, WebSocket auth)
# ---------------------------------------------------------------------------

def hash_password(password: str) -> str:
    return _default_hasher.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return _default_hasher.verify(plain, hashed)


def create_access_token(data: dict) -> str:
    return _default_token_service.create_token(data)


def decode_token(token: str) -> dict | None:
    return _default_token_service.decode_token(token)
