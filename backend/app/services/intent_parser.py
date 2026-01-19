import json
import logging
import os
import httpx
from datetime import date
from typing import Optional, get_args
from dotenv import load_dotenv
from app.schemas.intents import ParsedIntent, INTENT_TYPES
from app.config.prompts import LLM_INTENT_SYSTEM_PROMPT

load_dotenv()

logger = logging.getLogger(__name__)

API_KEY = os.getenv("AZURE_OPENAI_API_KEY")
if not API_KEY:
    raise ValueError("AZURE_OPENAI_API_KEY environment variable not set")

GPT_URL = os.getenv(
    "AZURE_OPENAI_GPT_URL",
    "***REMOVED***/openai/deployments/gpt-4.1/chat/completions?api-version=2025-01-01-preview",
)

VALID_INTENT_TYPES = list(get_args(INTENT_TYPES))


class IntentParseError(Exception):
    pass


async def parse_intent(
    message: str, context: Optional[dict] = None, today: Optional[date] = None
) -> ParsedIntent:
    if today is None:
        today = date.today()

    user_content = message
    if context:
        user_content = f"Context: {json.dumps(context)}\nMessage: {message}"

    headers = {"Content-Type": "application/json", "api-key": API_KEY}

    payload = {
        "messages": [
            {"role": "system", "content": LLM_INTENT_SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
        "temperature": 0.3,
        "max_tokens": 200,
    }

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                GPT_URL, headers=headers, json=payload, timeout=30.0
            )

            if response.status_code != 200:
                logger.error(f"LLM API error: {response.status_code}")
                raise IntentParseError(f"LLM API error: {response.status_code}")

            data = response.json()
            llm_output = data["choices"][0]["message"]["content"].strip()

            try:
                parsed = json.loads(llm_output)
            except json.JSONDecodeError:
                raise IntentParseError(
                    "LLM returned invalid JSON. Please rephrase your message."
                )

            if "error" in parsed:
                error_type = parsed["error"]
                if error_type == "ambiguous":
                    raise IntentParseError(
                        "I'm not sure what you mean. Could you rephrase?"
                    )
                elif error_type == "unclear":
                    raise IntentParseError(
                        "I didn't understand that. Try telling me what you read or asking about your progress."
                    )
                else:
                    raise IntentParseError(
                        f"Could not understand: {parsed.get('error')}"
                    )

            intent_type = parsed.get("intent")
            if intent_type not in VALID_INTENT_TYPES:
                raise IntentParseError(f"Unknown intent: {intent_type}")

            result = ParsedIntent(
                intent=intent_type,
                book_title=parsed.get("book_title"),
                pages=parsed.get("pages"),
                date=(
                    parsed.get("date")
                    if parsed.get("date")
                    else today if intent_type == "ADD_READING" else None
                ),
                month=parsed.get("month"),
                year=parsed.get("year"),
                limit=(
                    parsed.get("limit", 10)
                    if intent_type == "LIST_RECENT_READS"
                    else None
                ),
                genre=parsed.get("genre"),
                based_on_history=parsed.get("based_on_history"),
                goal_type=parsed.get("goal_type"),
            )

            return result

    except httpx.RequestError as e:
        logger.error(f"Request error calling LLM API: {str(e)}")
        raise IntentParseError(f"Failed to reach AI service: {str(e)}")
