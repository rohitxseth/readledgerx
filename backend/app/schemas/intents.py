from __future__ import annotations
from datetime import date as date_type
from typing import Literal, Optional, List, Dict, Any, Union
from pydantic import BaseModel, Field


# Valid intent types (lock this enum)
INTENT_TYPES = Literal[
    "ADD_READING",
    "SHOW_BOOK_PROGRESS",
    "CONVERSATION",
    "UNKNOWN",
]

# Confidence source tracking
CONFIDENCE_SOURCE = Literal["rule", "llm"]


class ParsedIntent(BaseModel):
    """Canonical envelope for all parsed intents.

    Every intent conforms to this structure:
    - intent: The intent type (ADD_READING, SHOW_BOOK_PROGRESS, CONVERSATION, UNKNOWN)
    - version: Protocol version (always 1 for now)
    - confidence: Float between 0.0 and 1.0
    - source: Where the confidence came from (rule-based or LLM)
    - payload: Intent-specific parameters as a flat dict

    Payload structure by intent type:
    - ADD_READING: {"book_title": str, "pages": int, "read_on": str (ISO date) or None}
    - SHOW_BOOK_PROGRESS: {"book_title": str or None}
    - CONVERSATION: {"category": str or None} or {}
    - UNKNOWN: {}

    Backend guarantees:
    - Never trust raw text once envelope exists
    - Confidence gate: if intent == "UNKNOWN" or confidence < 0.6, return clarification
    - No user_id, book_id, or derived values in payload
    """

    intent: INTENT_TYPES
    version: int = Field(default=1, ge=1)
    confidence: float = Field(..., ge=0.0, le=1.0)
    source: CONFIDENCE_SOURCE
    payload: Dict[str, Any] = Field(default_factory=dict)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1)
    context: Optional[Dict[str, Any]] = None


class UIAction(BaseModel):
    label: str
    action: str
    payload: Dict[str, Any] = Field(default_factory=dict)


class UIInstruction(BaseModel):
    type: Literal["BOOK_PROGRESS_CARD", "READING_SUMMARY_CARD", "READING_LIST_CARD"]
    data: Dict[str, Any]
    actions: List[UIAction] = Field(default_factory=list)


class ChatResponse(BaseModel):
    reply: str
    action_taken: Optional[str] = None
    ui: Optional[UIInstruction] = None
