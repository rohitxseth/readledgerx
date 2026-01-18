"""Intent Parser Service - LLM to structured JSON.

LLM is used ONLY to parse natural language into structured intents.
LLM MUST NOT decide UI, call APIs, write SQL, or execute logic.
"""
import json
import logging
import os
import httpx
from datetime import date
from typing import Optional, get_args
from dotenv import load_dotenv
from app.schemas.intents import ParsedIntent, INTENT_TYPES

load_dotenv()

logger = logging.getLogger(__name__)

API_KEY = os.getenv("AZURE_OPENAI_API_KEY")
if not API_KEY:
    raise ValueError("AZURE_OPENAI_API_KEY environment variable not set")

GPT_URL = os.getenv(
    "AZURE_OPENAI_GPT_URL",
    "***REMOVED***/openai/deployments/gpt-4.1/chat/completions?api-version=2025-01-01-preview"
)

VALID_INTENT_TYPES = list(get_args(INTENT_TYPES))

SYSTEM_PROMPT = """You are an intent parser for a reading tracker app. Your ONLY job is to convert user messages into structured JSON.

You MUST output ONLY valid JSON matching one of these intents:

1. ADD_READING - User wants to log pages read
   {"intent": "ADD_READING", "book_title": "string", "pages": number, "date": "YYYY-MM-DD" or null}

2. SHOW_BOOK_PROGRESS - User wants to check progress on a book
   {"intent": "SHOW_BOOK_PROGRESS", "book_title": "string"}

3. SHOW_MONTHLY_SUMMARY - User wants their monthly reading summary
   {"intent": "SHOW_MONTHLY_SUMMARY", "month": number or null, "year": number or null}

4. LIST_RECENT_READS - User wants to see recent reading activity
   {"intent": "LIST_RECENT_READS", "limit": number or null}

5. CONVERSATION - User is greeting you or engaging in casual conversation.
   {"intent": "CONVERSATION", "message": "string"}

6. UNKNOWN - User's intent is ambiguous or not recognized
   {"intent": "UNKNOWN"}

RULES:
- Output ONLY the JSON object, no other text
- If date is not specified for ADD_READING, use null (backend will use today)
- If you cannot determine the intent, output: {"error": "ambiguous"}
- If the message is unclear, output: {"error": "unclear"}
- NEVER guess book titles - use exactly what user said
- NEVER make up data

Examples:
User: "I read 30 pages of Atomic Habits today"
Output: {"intent": "ADD_READING", "book_title": "Atomic Habits", "pages": 30, "date": null}

User: "How far am I in The Hobbit?"  
Output: {"intent": "SHOW_BOOK_PROGRESS", "book_title": "The Hobbit"}

User: "What did I read this month?"
Output: {"intent": "SHOW_MONTHLY_SUMMARY", "month": null, "year": null}

User: "Show my recent reading"
Output: {"intent": "LIST_RECENT_READS", "limit": null}

User: "Hello"
Output: {"intent": "CONVERSATION"}
"""


class IntentParseError(Exception):
    """Raised when LLM cannot parse a valid intent."""
    pass


async def parse_intent(
    message: str, 
    context: Optional[dict] = None,
    today: Optional[date] = None
) -> ParsedIntent:
    """Parse user message into structured intent using LLM.
    
    Args:
        message: User's natural language message
        context: Optional context from UI actions (e.g., book_id)
        today: Date to use as "today" for relative dates (for testing)
    
    Returns:
        ParsedIntent with structured data
    
    Raises:
        IntentParseError: If LLM cannot parse or returns invalid JSON
    """
    if today is None:
        today = date.today()
    
    logger.info(f"Parsing intent from message: {message[:100]}")
    
    # Build context-aware prompt
    user_content = message
    if context:
        logger.info(f"Using context for intent parsing: {context}")
        user_content = f"Context: {json.dumps(context)}\nMessage: {message}"
    
    headers = {
        "Content-Type": "application/json",
        "api-key": API_KEY
    }
    
    payload = {
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_content}
        ],
        "temperature": 0.3,
        "max_tokens": 200
    }
    
    try:
        logger.info("Calling LLM API for intent parsing")
        async with httpx.AsyncClient() as client:
            response = await client.post(
                GPT_URL, headers=headers, json=payload, timeout=30.0
            )
            
            if response.status_code != 200:
                logger.error(f"LLM API returned error status: {response.status_code} - {response.text[:200]}")
                raise IntentParseError(f"LLM API error: {response.status_code}")
            
            data = response.json()
            llm_output = data["choices"][0]["message"]["content"].strip()
            logger.info(f"LLM response received: {llm_output[:200]}")
            
            # Parse JSON from LLM
            try:
                parsed = json.loads(llm_output)
            except json.JSONDecodeError as e:
                logger.error(f"LLM returned invalid JSON: {llm_output[:200]} - Error: {str(e)}")
                raise IntentParseError("LLM returned invalid JSON. Please rephrase your message.")
            
            # Check for error response
            if "error" in parsed:
                error_type = parsed["error"]
                logger.warning(f"LLM returned error response: {error_type}")
                if error_type == "ambiguous":
                    raise IntentParseError("I'm not sure what you mean. Could you rephrase?")
                elif error_type == "unclear":
                    raise IntentParseError("I didn't understand that. Try telling me what you read or asking about your progress.")
                else:
                    raise IntentParseError(f"Could not understand: {parsed.get('error')}")
            
            # Validate intent type against schema
            intent_type = parsed.get("intent")
            if intent_type not in VALID_INTENT_TYPES:
                logger.error(f"Unknown intent type returned by LLM: {intent_type}")
                raise IntentParseError(f"Unknown intent: {intent_type}")
            
            # Build ParsedIntent with defaults
            result = ParsedIntent(
                intent=intent_type,
                book_title=parsed.get("book_title"),
                pages=parsed.get("pages"),
                date=parsed.get("date") if parsed.get("date") else today if intent_type == "ADD_READING" else None,
                month=parsed.get("month"),
                year=parsed.get("year"),
                limit=parsed.get("limit", 10) if intent_type == "LIST_RECENT_READS" else None
            )
            
            logger.info(f"Successfully parsed intent: {intent_type}")
            return result
            
    except httpx.RequestError as e:
        logger.error(f"Request error calling LLM API: {str(e)}", exc_info=True)
        raise IntentParseError(f"Failed to reach AI service: {str(e)}")
