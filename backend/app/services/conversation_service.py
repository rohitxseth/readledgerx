import logging
import random
import re
import uuid

logger = logging.getLogger(__name__)


# Response templates for different scenarios
GREETING_RESPONSES = [
    "Hi there! I'm Ria, your reading companion. I'm here to help you track your reading progress. Have you logged any reading today?",
    "Hello! I'm Ria, and I'm excited to help you discover your reading habits. What book are you reading right now?",
    "Hey! I'm Ria, your reading assistant. I'd love to help you track your reading journey. What would you like to do?",
    "Hi! I'm Ria from Readledger. I'm always happy to help with your reading progress. How can I assist you today?",
]

CAPABILITY_RESPONSES = [
    "I'm here to help you track your reading journey! You can log pages you've read, check your progress on any book, see monthly summaries, or view your recent reading activity. What would you like to try?",
    "I can help you log reading progress, check how far you are in any book, see your monthly reading summaries, and view your recent reading activity. What interests you?",
    "I'm your reading companion! I help you log pages read, track book progress, view monthly summaries, and see your recent reading. What would you like to do?",
]

OFF_TOPIC_RESPONSES = [
    "I'm more of a book person! But I can tell you all about your reading progress. What book would you like to check on?",
    "I'm focused on helping with your reading journey! Would you like to log some pages or check your progress on a book?",
    "I'm here to help with reading! You can tell me what you've read, ask about your progress, or see your reading summaries. What would you like to try?",
]

THANKS_RESPONSES = [
    "You're welcome! Happy to help with your reading journey. Is there anything else you'd like to know?",
    "My pleasure! I'm always here to help you track your reading. What else can I do for you?",
    "Glad I could help! Feel free to ask me about your reading progress anytime.",
]

GOODBYE_RESPONSES = [
    "Goodbye! Happy reading! 📚",
    "See you later! Keep up the great reading!",
    "Bye! Don't forget to log your reading progress!",
    "Farewell! I'll be here whenever you need help tracking your reading!",
]

ENCOURAGEMENT_RESPONSES = [
    "That's wonderful! Keep up the great reading! 📚",
    "Awesome! Reading is such a great habit. What else would you like to track?",
    "Fantastic! I'm here whenever you need to log more reading or check your progress.",
]

DEFAULT_RESPONSES = [
    "I'm Ria, your reading companion! I can help you log reading progress, check book progress, see monthly summaries, or view recent reading activity. What would you like to do?",
    "I'm here to help with your reading journey! You can tell me what you've read, ask about your progress on any book, or see your reading summaries. What interests you?",
    "I'd love to help you track your reading! Try saying something like 'I read 30 pages of [book name]' or 'How far am I in [book name]?'",
]


def _normalize_message(message: str) -> str:
    """Normalize message for pattern matching."""
    return message.lower().strip()


def _contains_any(message: str, keywords: list[str]) -> bool:
    """Check if message contains any of the keywords."""
    normalized = _normalize_message(message)
    return any(keyword.lower() in normalized for keyword in keywords)


def _matches_pattern(message: str, patterns: list[str]) -> bool:
    """Check if message matches any regex pattern."""
    normalized = _normalize_message(message)
    return any(re.search(pattern, normalized, re.IGNORECASE) for pattern in patterns)


def _get_response_category(user_message: str) -> str:
    """Determine the category of user message for appropriate response."""
    normalized = _normalize_message(user_message)
    
    # Greetings
    greeting_keywords = ["hello", "hi", "hey", "greetings", "good morning", "good afternoon", "good evening", "howdy","namaste"]
    greeting_patterns = [r"^(hi|hey|hello|namaste)[\s!]*$", r"^how\s+are\s+you", r"^what's\s+up", r"^what\s+is\s+up"]
    if _contains_any(user_message, greeting_keywords) or _matches_pattern(user_message, greeting_patterns):
        return "greeting"
    
    # Capability questions
    capability_keywords = ["what can you", "what do you", "how can you", "what are you", "what's your", "what is your", 
                          "help me", "what help", "capabilities", "features", "what do", "tell me about"]
    capability_patterns = [r"what\s+can\s+you", r"what\s+do\s+you\s+do", r"how\s+can\s+you\s+help", 
                          r"what\s+are\s+you", r"what's\s+your\s+purpose", r"who\s+are\s+you"]
    if _contains_any(user_message, capability_keywords) or _matches_pattern(user_message, capability_patterns):
        return "capability"
    
    # Thanks
    thanks_keywords = ["thank", "thanks", "appreciate", "grateful"]
    if _contains_any(user_message, thanks_keywords):
        return "thanks"
    
    # Goodbye
    goodbye_keywords = ["bye", "goodbye", "see you", "farewell", "later", "gotta go", "have to go"]
    goodbye_patterns = [r"^(bye|goodbye|see\s+ya)[\s!]*$"]
    if _contains_any(user_message, goodbye_keywords) or _matches_pattern(user_message, goodbye_patterns):
        return "goodbye"
    
    # Off-topic queries (jokes, unrelated questions)
    off_topic_keywords = ["joke", "funny", "weather", "sports", "news", "politics", "recipe", "cooking", 
                         "movie", "music", "game", "sport", "tell me a", "make me laugh"]
    off_topic_patterns = [r"tell\s+me\s+a\s+joke", r"what's\s+the\s+weather", r"how's\s+the\s+weather"]
    if _contains_any(user_message, off_topic_keywords) or _matches_pattern(user_message, off_topic_patterns):
        return "off_topic"
    
    # Questions about reading/books (but not specific intents)
    reading_keywords = ["book", "reading", "read", "pages", "progress", "summary", "habit"]
    if _contains_any(user_message, reading_keywords):
        return "reading_related"
    
    # Default
    return "default"


def _select_response(category: str, user_message: str, user_uuid: uuid.UUID) -> str:
    """Select appropriate response based on category."""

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


async def handle_conversation(
    user_message: str,
    user_uuid: uuid.UUID
) -> str:
    logger.info(f"Handling general chat deterministically for user {user_uuid}: {user_message[:100]}")
    
    if not user_message or not user_message.strip():
        user_message = "Hello"
    
    # Determine response category
    category = _get_response_category(user_message)
    logger.info(f"Detected category '{category}' for message: {user_message[:50]}")
    
    # Select appropriate response
    response = _select_response(category, user_message, user_uuid)
    logger.info(f"Generated response: {response[:100]}")
    
    return response
