from __future__ import annotations
from datetime import date as date_type
from typing import Literal, Optional, List, Dict, Any, Union
from pydantic import BaseModel, Field


class AddReadingIntent(BaseModel):
    intent: Literal["ADD_READING"] = "ADD_READING"
    book_title: str
    pages: int = Field(..., gt=0)
    date: Optional[date_type] = None


class ShowBookProgressIntent(BaseModel):
    intent: Literal["SHOW_BOOK_PROGRESS"] = "SHOW_BOOK_PROGRESS"
    book_title: str


class ShowMonthlySummaryIntent(BaseModel):
    intent: Literal["SHOW_MONTHLY_SUMMARY"] = "SHOW_MONTHLY_SUMMARY"
    month: Optional[int] = Field(default=None, ge=1, le=12)
    year: Optional[int] = None


class ListRecentReadsIntent(BaseModel):
    intent: Literal["LIST_RECENT_READS"] = "LIST_RECENT_READS"
    limit: Optional[int] = Field(default=10, ge=1, le=50)


class GetBookRecommendationIntent(BaseModel):
    intent: Literal["GET_BOOK_RECOMMENDATION"] = "GET_BOOK_RECOMMENDATION"
    genre: Optional[str] = None
    based_on_history: bool = True


class SetReadingGoalIntent(BaseModel):
    intent: Literal["SET_READING_GOAL"] = "SET_READING_GOAL"
    goal_type: Literal["daily", "weekly", "monthly"] = "daily"
    pages: int = Field(..., gt=0)


class GetReadingGoalIntent(BaseModel):
    intent: Literal["GET_READING_GOAL"] = "GET_READING_GOAL"


# Union type for all valid intents
INTENT_TYPES = Literal[
    "ADD_READING",
    "SHOW_BOOK_PROGRESS",
    "SHOW_MONTHLY_SUMMARY",
    "LIST_RECENT_READS",
    "GET_BOOK_RECOMMENDATION",
    "SET_READING_GOAL",
    "GET_READING_GOAL",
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
    genre: Optional[str] = None
    based_on_history: Optional[bool] = None
    goal_type: Optional[Literal["daily", "weekly", "monthly"]] = None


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
