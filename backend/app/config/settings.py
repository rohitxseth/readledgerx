from typing import Self

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

_PLACEHOLDER_SECRET = "replace-with-a-random-32-byte-string"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    database_url: str = "postgresql+asyncpg://user:password@localhost:5433/readledger"

    jwt_secret_key: str = ""

    openai_api_key: str | None = None
    openai_model: str = "gpt-6-luna"
    # Chat Completions rejects tool calls from recent models while reasoning is
    # on. Set it to an empty string for older models without this parameter.
    openai_reasoning_effort: str | None = "none"
    google_books_api_key: str | None = None
    resend_api_key: str | None = None
    email_from: str = "ReadLedger <login@readledger.in>"

    # Usage caps, enforced in app/core/usage_limits.py. 0 means unlimited.
    daily_requests_per_guest: int = 0
    daily_requests_per_user: int = 0
    daily_requests_total: int = 0
    monthly_requests_total: int = 0
    daily_signups_total: int = 0
    daily_demos_total: int = 0
    daily_codes_per_email: int = 0
    daily_codes_total: int = 0

    @field_validator("database_url")
    @classmethod
    def _use_asyncpg(cls, value: str) -> str:
        """Accept the postgresql:// URL that hosts such as Neon hand out."""
        url = make_url(value)
        if url.drivername in ("postgres", "postgresql"):
            url = url.set(drivername="postgresql+asyncpg")
        # libpq options that asyncpg names differently or doesn't have.
        if "sslmode" in url.query:
            url = url.update_query_dict({"ssl": url.query["sslmode"]})
        url = url.difference_update_query(["sslmode", "channel_binding"])
        return url.render_as_string(hide_password=False)

    @model_validator(mode="after")
    def _reject_insecure_jwt_secret(self) -> Self:
        secret = self.jwt_secret_key.strip()
        if len(secret) < 32 or secret == _PLACEHOLDER_SECRET:
            raise ValueError(
                "JWT_SECRET_KEY must be your own random value of at least 32 "
                "characters. Generate one with:\n"
                '  python -c "import secrets; print(secrets.token_urlsafe(32))"\n'
                "then set it in backend/.env (see backend/.env.example)."
            )
        return self


settings = Settings()
