import json
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

# Everything here reaches the LLM prompt, so its size is a cost.
MAX_MESSAGE_CHARS = 1000
MAX_PAYLOAD_CHARS = 2000


class MessageType(StrEnum):
    TEXT = "text"
    ACTION_CLICK = "action_click"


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
    session_id: UUID | None = Field(None, description="Null to start a new session.")
    session_name: str | None = Field(None, max_length=200)
    message: str | None = Field(None, max_length=MAX_MESSAGE_CHARS)
    message_type: MessageType = MessageType.TEXT
    action_data: ChatActionData | None = None


class ChatResponse(BaseModel):
    session_id: str
    message_id: str
    response: dict[str, Any]
    suggestions: list[str | dict[str, Any]] = []
