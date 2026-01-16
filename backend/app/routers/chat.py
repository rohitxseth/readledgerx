from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional
from datetime import datetime
import asyncio

router = APIRouter(
    prefix="/chat",
    tags=["chat"],
)

class ChatMessage(BaseModel):
    message: string 

class ChatResponse(BaseModel):
    response: str
    intent: Optional[str] = None
    data: Optional[dict] = None

@router.post("/message")
async def process_message(chat_msg: ChatMessage):
    # Simulate processing delay
    await asyncio.sleep(1)
    
    # Mock simple intent parsing for MVP
    msg_lower = chat_msg.message.lower()
    
    if "read" in msg_lower and "pages" in msg_lower:
        return {
            "response": "I've logged that reading session!",
            "intent": "ADD_READING",
            "data": {"book": "Detected Book", "pages": 25} # Mock data
        }
    
    if "hello" in msg_lower or "hi" in msg_lower:
        return {
             "response": "Hello! What did you read today?",
             "intent": "GREETING"
        }

    return {
        "response": "I am listening. Tell me about your reading.",
        "intent": "UNKNOWN"
    }
