from typing import Optional, Dict, Any
from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1)


class UIComponent(BaseModel):
    type: str
    data: Dict[str, Any] | list | None = None


class ChatResponse(BaseModel):
    reply: str
    ui: UIComponent | None = None
