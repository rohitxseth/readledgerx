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
    RECOMMENDATION_RESPONSES,
    READING_TIPS_RESPONSES,
    MOTIVATION_RESPONSES,
    POSITIVE_ENCOURAGEMENT_RESPONSES,
    SUPPORTIVE_RESPONSES,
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


def _detect_sentiment(message: str) -> str:
    """Detect the sentiment/emotion in the user's message."""
    normalized = _normalize_message(message)

    # Positive sentiment
    positive_keywords = [
        "love",
        "great",
        "amazing",
        "awesome",
        "fantastic",
        "wonderful",
        "excellent",
        "brilliant",
        "happy",
        "excited",
        "enjoy",
        "enjoying",
    ]
    if _contains_any(message, positive_keywords):
        return "positive"

    # Frustrated sentiment
    frustrated_keywords = [
        "struggling",
        "hard",
        "difficult",
        "can't",
        "confused",
        "lost",
        "don't understand",
        "frustrated",
        "help",
        "stuck",
    ]
    if _contains_any(message, frustrated_keywords):
        return "frustrated"

    # Motivational need
    motivational_keywords = [
        "should i",
        "worth it",
        "give up",
        "lazy",
        "tired",
        "unmotivated",
        "procrastinating",
        "not reading",
    ]
    if _contains_any(message, motivational_keywords):
        return "needs_motivation"

    return "neutral"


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
        "sup",
        "yo",
    ]
    greeting_patterns = [
        r"^(hi|hey|hello|namaste|yo|sup)[\s!]*$",
        r"^how\s+are\s+you",
        r"^what's\s+up",
        r"^what\s+is\s+up",
        r"^how\s+do\s+you\s+do",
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

    # Book recommendations
    recommendation_keywords = [
        "recommend",
        "suggestion",
        "should i read",
        "what to read",
        "book recommendation",
        "suggest a book",
        "looking for a book",
        "any good books",
        "what book",
        "which book",
    ]
    recommendation_patterns = [
        r"recommend\s+(a\s+)?book",
        r"what\s+should\s+i\s+read",
        r"suggest\s+(a\s+)?book",
        r"looking\s+for\s+(a\s+)?book",
    ]
    if _contains_any(user_message, recommendation_keywords) or _matches_pattern(
        user_message, recommendation_patterns
    ):
        return "book_recommendation"

    # Reading tips and advice
    tips_keywords = [
        "how to read",
        "reading tips",
        "read faster",
        "read better",
        "improve reading",
        "reading habit",
        "build a habit",
        "start reading",
        "reading routine",
    ]
    tips_patterns = [
        r"how\s+to\s+read\s+(more|faster|better)",
        r"tips\s+for\s+reading",
        r"build.*reading.*habit",
    ]
    if _contains_any(user_message, tips_keywords) or _matches_pattern(
        user_message, tips_patterns
    ):
        return "reading_tips"

    # Motivation and encouragement
    motivation_keywords = [
        "motivate",
        "inspire",
        "give up",
        "not motivated",
        "struggling to read",
        "can't focus",
        "losing interest",
    ]
    if _contains_any(user_message, motivation_keywords):
        return "motivation"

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


def _select_response(
    category: str, user_message: str, user_uuid: uuid.UUID, sentiment: str = "neutral"
) -> str:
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
    elif category == "book_recommendation":
        return random.choice(RECOMMENDATION_RESPONSES)
    elif category == "reading_tips":
        return random.choice(READING_TIPS_RESPONSES)
    elif category == "motivation":
        return random.choice(MOTIVATION_RESPONSES)
    elif category == "reading_related":
        if sentiment == "positive":
            return random.choice(POSITIVE_ENCOURAGEMENT_RESPONSES)
        elif sentiment == "frustrated":
            return random.choice(SUPPORTIVE_RESPONSES)
        else:
            return random.choice(ENCOURAGEMENT_RESPONSES)
    else:
        return random.choice(DEFAULT_RESPONSES)


async def handle_conversation(user_message: str, user_uuid: uuid.UUID) -> str:
    """Handle conversational intents with sentiment awareness."""
    if not user_message or not user_message.strip():
        user_message = "Hello"

    category = _get_response_category(user_message)
    sentiment = _detect_sentiment(user_message)
    response = _select_response(category, user_message, user_uuid, sentiment)

    logger.info(f"Conversation - Category: {category}, Sentiment: {sentiment}")
    return response
