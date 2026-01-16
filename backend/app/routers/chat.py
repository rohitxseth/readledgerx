from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional
import httpx
import os

router = APIRouter(
    prefix="/chat",
    tags=["chat"],
)

# Azure OpenAI Credentials
API_KEY = "***REMOVED***"
GPT_URL = "***REMOVED***/openai/deployments/gpt-4.1/chat/completions?api-version=2025-01-01-preview"

class ChatMessage(BaseModel):
    message: str

class ChatResponse(BaseModel):
    response: str
    intent: Optional[str] = None
    data: Optional[dict] = None

@router.post("/message")
async def process_message(chat_msg: ChatMessage):
    headers = {
        "Content-Type": "application/json",
        "api-key": API_KEY
    }
    
    payload = {
        "messages": [
            {
                "role": "system", 
                "content": "You are Ria, a helpful personal reading assistant for the ReadLedger app. You help users track their reading, suggest books based on their history, and answer questions about literature. Keep your responses concise and friendly."
            },
            {"role": "user", "content": chat_msg.message}
        ],
        "temperature": 0.7,
        "max_tokens": 800
    }

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(GPT_URL, headers=headers, json=payload, timeout=30.0)
            
            if response.status_code != 200:
                print(f"Error from OpenAI: {response.text}")
                raise HTTPException(status_code=500, detail="Failed to communicate with AI service")
            
            data = response.json()
            ai_message = data["choices"][0]["message"]["content"]
            
            return {
                "response": ai_message,
                "intent": "CHAT", # Placeholder as we aren't doing strict intent classification yet
                "data": None
            }
            
    except Exception as e:
        print(f"Exception calling OpenAI: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error processed chat message")
