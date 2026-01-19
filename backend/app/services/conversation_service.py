import logging
import random
import re
import uuid
from app.config.responses import (
    GREETING_RESPONSES,
    CAPABILITY_RESPONSES,
    OFF_TOPIC_RESPONSES,
    THANKS_RESPONSES,
    GOODBYE_RESPONSES,
    ENCOURAGEMENT_RESPONSES,
    DEFAULT_RESPONSES,
)

logger = logging.getLogger(__name__)


def _normalize_message(message: str) -> str:
    return message.lower().strip()


def _contains_any(message: str, keywords: list[str]) -> bool:
    normalized = _normalize_message(message)
    return any(keyword.lower() in normalized for keyword in keywords)


def _matches_pattern(message: str, patterns: list[str]) -> bool:
    normalized = _normalize_message(message)
    return any(re.search(pattern, normalized, re.IGNORECASE) for pattern in patterns)


def _get_response_category(user_message: str) -> str:
    normalized = _normalize_message(user_message)

    # Greetings
    greeting_keywords = [
        "hello",
        "hi",
        "hey",
        "greetings",
        "good morning",
        "good afternoon",
        "good evening",
        "howdy",
        "namaste",
    ]
    greeting_patterns = [
        r"^(hi|hey|hello|namaste)[\s!]*$",
        r"^how\s+are\s+you",
        r"^what's\s+up",
        r"^what\s+is\s+up",
    ]
    if _contains_any(user_message, greeting_keywords) or _matches_pattern(
        user_message, greeting_patterns
    ):
        return "greeting"

    # Capability questions
    capability_keywords = [
        "what can you",
        "what do you",
        "how can you",
        "what are you",
        "what's your",
        "what is your",
        "help me",
        "what help",
        "capabilities",
        "features",
        "what do",
        "tell me about",
    ]
    capability_patterns = [
        r"what\s+can\s+you",
        r"what\s+do\s+you\s+do",
        r"how\s+can\s+you\s+help",
        r"what\s+are\s+you",
        r"what's\s+your\s+purpose",
        r"who\s+are\s+you",
    ]
    if _contains_any(user_message, capability_keywords) or _matches_pattern(
        user_message, capability_patterns
    ):
        return "capability"

    # Thanks
    thanks_keywords = ["thank", "thanks", "appreciate", "grateful"]
    if _contains_any(user_message, thanks_keywords):
        return "thanks"

    # Goodbye
    goodbye_keywords = [
        "bye",
        "goodbye",
        "see you",
        "farewell",
        "later",
        "gotta go",
        "have to go",
    ]
    goodbye_patterns = [r"^(bye|goodbye|see\s+ya)[\s!]*$"]
    if _contains_any(user_message, goodbye_keywords) or _matches_pattern(
        user_message, goodbye_patterns
    ):
        return "goodbye"

    # Off-topic queries (jokes, unrelated questions)
    off_topic_keywords = [
        "joke",
        "funny",
        "weather",
        "sports",
        "news",
        "politics",
        "recipe",
        "cooking",
        "movie",
        "music",
        "game",
        "sport",
        "tell me a",
        "make me laugh",
    ]
    off_topic_patterns = [
        r"tell\s+me\s+a\s+joke",
        r"what's\s+the\s+weather",
        r"how's\s+the\s+weather",
    ]
    if _contains_any(user_message, off_topic_keywords) or _matches_pattern(
        user_message, off_topic_patterns
    ):
        return "off_topic"

    # Questions about reading/books (but not specific intents)
    reading_keywords = [
        "book",
        "reading",
        "read",
        "pages",
        "progress",
        "summary",
        "habit",
    ]
    if _contains_any(user_message, reading_keywords):
        return "reading_related"

    # Default
    return "default"


def _select_response(category: str, user_message: str, user_uuid: uuid.UUID) -> str:
    random.seed(hash(f"{user_uuid}{user_message[:20]}") % (2**32))

    if category == "greeting":
        return random.choice(GREETING_RESPONSES)
    elif category == "capability":
        return random.choice(CAPABILITY_RESPONSES)
    elif category == "thanks":
        return random.choice(THANKS_RESPONSES)
    elif category == "goodbye":
        return random.choice(GOODBYE_RESPONSES)
    elif category == "off_topic":
        return random.choice(OFF_TOPIC_RESPONSES)
    elif category == "reading_related":
        return random.choice(ENCOURAGEMENT_RESPONSES)
    else:
        return random.choice(DEFAULT_RESPONSES)


async def handle_conversation(user_message: str, user_uuid: uuid.UUID) -> str:
    if not user_message or not user_message.strip():
        user_message = "Hello"

    category = _get_response_category(user_message)
    response = _select_response(category, user_message, user_uuid)

    return response
