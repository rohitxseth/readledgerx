from typing import Self

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

_INSECURE_SECRETS = {
    "",
    "your-secret-key",
    "replace-with-a-random-32-byte-string",
    "changeme",
    "secret",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    database_url: str = "postgresql+asyncpg://user:password@localhost:5433/readledger"

    jwt_secret_key: str = ""
    algorithm: str = "HS256"

    azure_openai_endpoint: str | None = None
    azure_openai_api_key: str | None = None
    azure_openai_deployment: str | None = None
    azure_openai_api_version: str = "2024-02-15-preview"
    openai_api_key: str | None = None
    openai_model: str = "gpt-6-luna"
    # Chat Completions rejects tool calls from recent models while reasoning is
    # on. Set it to an empty string for older models without this parameter.
    openai_reasoning_effort: str | None = "none"
    llm_temperature: float = 0.0
    llm_max_output_tokens: int = 600
    google_books_api_key: str | None = None
    resend_api_key: str | None = None
    email_from: str = "ReadLedger <login@readledger.in>"

    # Daily caps, enforced in app/core/usage_limits.py. 0 means unlimited.
    daily_requests_per_user: int = 0
    daily_requests_total: int = 0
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
        if self.jwt_secret_key.strip() in _INSECURE_SECRETS:
            raise ValueError(
                "JWT_SECRET_KEY is missing or set to a placeholder value. "
                "Generate one with:\n"
                '  python -c "import secrets; print(secrets.token_urlsafe(32))"\n'
                "then set it in backend/.env (see backend/.env.example)."
            )
        if len(self.jwt_secret_key) < 32:
            raise ValueError(
                f"JWT_SECRET_KEY is too short ({len(self.jwt_secret_key)} chars). "
                "Use at least 32 characters."
            )
        return self


settings = Settings()
