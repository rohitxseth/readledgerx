"""Pydantic schemas for intent validation.

LLM output MUST be valid JSON matching one of these schemas.
Any invalid JSON or unknown intent results in a hard fail.
"""

from __future__ import annotations
from datetime import date as date_type
from typing import Literal, Optional, List, Dict, Any, Union
from pydantic import BaseModel, Field


class AddReadingIntent(BaseModel):
    """Intent: User wants to log reading progress."""

    intent: Literal["ADD_READING"] = "ADD_READING"
    book_title: str = Field(..., description="Title of the book")
    pages: int = Field(..., gt=0, description="Number of pages read")
    date: Optional[date_type] = Field(
        default=None, description="Date of reading, defaults to today"
    )


class ShowBookProgressIntent(BaseModel):
    """Intent: User wants to see progress on a specific book."""

    intent: Literal["SHOW_BOOK_PROGRESS"] = "SHOW_BOOK_PROGRESS"
    book_title: str = Field(..., description="Title of the book")


class ShowMonthlySummaryIntent(BaseModel):
    """Intent: User wants to see their monthly reading summary."""

    intent: Literal["SHOW_MONTHLY_SUMMARY"] = "SHOW_MONTHLY_SUMMARY"
    month: Optional[int] = Field(
        default=None, ge=1, le=12, description="Month number (1-12)"
    )
    year: Optional[int] = Field(default=None, description="Year (e.g., 2026)")


class ListRecentReadsIntent(BaseModel):
    """Intent: User wants to see their recent reading activity."""

    intent: Literal["LIST_RECENT_READS"] = "LIST_RECENT_READS"
    limit: Optional[int] = Field(
        default=10, ge=1, le=50, description="Number of recent reads"
    )


# Union type for all valid intents
INTENT_TYPES = Literal[
    "ADD_READING",
    "SHOW_BOOK_PROGRESS",
    "SHOW_MONTHLY_SUMMARY",
    "LIST_RECENT_READS",
    "CONVERSATION",
    "UNKNOWN",
]


class ParsedIntent(BaseModel):
    """Wrapper for any parsed intent from LLM."""

    intent: INTENT_TYPES
    book_title: Optional[str] = None
    pages: Optional[int] = None
    date: Optional[date_type] = None
    month: Optional[int] = None
    year: Optional[int] = None
    limit: Optional[int] = None


# Request/Response schemas for chat endpoint
class ChatRequest(BaseModel):
    """Incoming chat message from user."""

    # user_id is derived from JWT token, not from client request
    message: str = Field(..., min_length=1, description="User's message")
    context: Optional[Dict[str, Any]] = Field(
        default=None, description="Optional context from UI actions"
    )


class UIAction(BaseModel):
    """Action button on UI cards."""

    label: str
    action: str
    payload: Dict[str, Any] = Field(default_factory=dict)


class UIInstruction(BaseModel):
    """UI rendering instruction from backend."""

    type: Literal["BOOK_PROGRESS_CARD", "READING_SUMMARY_CARD", "READING_LIST_CARD"]
    data: Dict[str, Any]
    actions: List[UIAction] = Field(default_factory=list)


class ChatResponse(BaseModel):
    """Response from chat endpoint."""

    reply: str = Field(..., description="Text response to user")
    action_taken: Optional[str] = Field(
        default=None, description="Intent that was processed"
    )
    ui: Optional[UIInstruction] = Field(
        default=None, description="UI component to render"
    )
