import json
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

# Everything here reaches the LLM prompt, so its size is a cost.
MAX_MESSAGE_CHARS = 1000
MAX_PAYLOAD_CHARS = 2000


class ChatActionData(BaseModel):
    action: str = Field(max_length=50)
    payload: dict[str, Any] = Field(default_factory=dict)

    @field_validator("payload")
    @classmethod
    def _bounded(cls, payload: dict[str, Any]) -> dict[str, Any]:
        if len(json.dumps(payload)) > MAX_PAYLOAD_CHARS:
            raise ValueError("Action payload is too large.")
        return payload


class ChatRequest(BaseModel):
    session_id: UUID | None = None
    message: str = Field("", max_length=MAX_MESSAGE_CHARS)
    action_data: ChatActionData | None = None

    @property
    def said(self) -> str:
        click = self.action_data
        return self.message or (f"[Action: {click.action}]" if click else "")
