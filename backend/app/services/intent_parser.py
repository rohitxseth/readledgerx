import json
import logging
import os
import re
import httpx
from datetime import date, datetime
from typing import Optional, get_args, Tuple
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


class RuleBasedIntentParser:
    """
    Rule-based intent parser using regex patterns and keyword matching.
    Provides fast, deterministic parsing for common intents, especially conversations.
    """

    # Confidence thresholds
    HIGH_CONFIDENCE = 0.9
    MEDIUM_CONFIDENCE = 0.7
    LOW_CONFIDENCE = 0.5

    # Conversation patterns - HIGH confidence (simple greetings, thanks, goodbyes)
    GREETING_PATTERNS = [
        r"^(hi|hello|hey|howdy|hola|namaste|yo|sup|wassup|greetings)[\s!.]*$",
        r"^good\s+(morning|afternoon|evening|day)[\s!.]*$",
        r"^(hi|hello|hey)\s+(there|friend|buddy|mate)[\s!.]*$",
    ]

    THANKS_PATTERNS = [
        r"^(thanks|thank\s+you|thx|ty|appreciate\s+it?)[\s!.]*$",
        r"^(thanks|thank\s+you)\s+(so\s+)?(much|a\s+lot)[\s!.]*$",
    ]

    GOODBYE_PATTERNS = [
        r"^(bye|goodbye|see\s+you|farewell|later|cya|catch\s+you\s+later)[\s!.]*$",
        r"^(have\s+a\s+)?(good|nice|great)\s+(day|night|one)[\s!.]*$",
    ]

    # Conversation keywords - MEDIUM to HIGH confidence
    GREETING_KEYWORDS = [
        "hello",
        "hi",
        "hey",
        "howdy",
        "hola",
        "namaste",
        "yo",
        "sup",
        "wassup",
        "good morning",
        "good afternoon",
        "good evening",
        "greetings",
    ]

    CAPABILITY_KEYWORDS = [
        "what can you",
        "what do you",
        "help me",
        "capabilities",
        "features",
        "what are you",
        "who are you",
        "what's your purpose",
        "how do you work",
        "what can i do",
        "show me",
        "tell me about",
        "what can do for me?",
        "how can you assist",
        "how can i use you",
        "why were you made",
        "what is your function",
    ]

    THANKS_KEYWORDS = [
        "thank",
        "thanks",
        "thx",
        "appreciate",
        "grateful",
        "gratitude",
        "much appreciated",
        "thank you so much",
        "thanks a lot",
        "love you",
    ]

    GOODBYE_KEYWORDS = [
        "bye",
        "goodbye",
        "see you",
        "farewell",
        "later",
        "cya",
        "catch you later",
    ]

    # ADD_READING patterns - MEDIUM to HIGH confidence
    ADD_READING_PATTERNS = [
        # "I read X pages" / "read X pages of Book"
        r"(?:i\s+)?(?:read|finished)\s+(\d+)\s+pages?(?:\s+(?:of|in|from))?\s*(.+?)(?:\s+(?:today|yesterday|on\s+\w+))?\s*$",
        # "read pages X-Y of Book"
        r"(?:i\s+)?(?:read|finished)\s+pages?\s+(\d+)\s*-\s*(\d+)(?:\s+(?:of|in|from))?\s*(.+?)(?:\s+(?:today|yesterday|on\s+\w+))?\s*$",
        # "finished chapter X" / "completed chapter X of Book"
        r"(?:i\s+)?(?:finished|completed|read)\s+chapter\s+(\d+)(?:\s+(?:of|in|from))?\s*(.+?)(?:\s+(?:today|yesterday|on\s+\w+))?\s*$",
        # "X pages done" / "X pages completed"
        r"(\d+)\s+pages?\s+(?:done|completed|finished)(?:\s+(?:of|in|from))?\s*(.+?)(?:\s+(?:today|yesterday|on\s+\w+))?\s*$",
    ]

    # SHOW_BOOK_PROGRESS patterns - MEDIUM to HIGH confidence
    PROGRESS_PATTERNS = [
        r"(?:how\s+far|where)\s+am\s+i(?:\s+in(?:\s+(?:reading|the|my))?)?\s+(.+?)\s*[?\s]*$",
        r"(?:what'?s|show|check)\s+(?:my\s+)?progress(?:\s+(?:on|in|for|with))?\s+(.+?)\s*[?\s]*$",
        r"(?:how\s+much|how\s+many\s+pages?)\s+(?:have\s+i\s+read|did\s+i\s+read)(?:\s+(?:of|in))?\s+(.+?)\s*[?\s]*$",
        r"(?:progress|status)(?:\s+(?:on|of|for))?\s+(.+?)\s*[?\s]*$",
    ]

    @classmethod
    def normalize(cls, text: str) -> str:
        """Normalize text for pattern matching."""
        return text.lower().strip()

    @classmethod
    def contains_keywords(cls, text: str, keywords: list) -> bool:
        """Check if text contains any of the keywords."""
        normalized = cls.normalize(text)
        return any(keyword in normalized for keyword in keywords)

    @classmethod
    def matches_pattern(cls, text: str, patterns: list) -> Optional[re.Match]:
        """Check if text matches any of the patterns."""
        normalized = cls.normalize(text)
        for pattern in patterns:
            match = re.search(pattern, normalized, re.IGNORECASE)
            if match:
                return match
        return None

    @classmethod
    def parse_add_reading(
        cls, text: str, today: date
    ) -> Optional[Tuple[ParsedIntent, float]]:
        """Parse ADD_READING intent with confidence score."""
        for pattern in cls.ADD_READING_PATTERNS:
            match = re.search(pattern, cls.normalize(text), re.IGNORECASE)
            if match:
                groups = match.groups()
                pages = None
                book_title = None
                confidence = cls.MEDIUM_CONFIDENCE

                # Pattern 1: "read X pages of Book"
                if len(groups) >= 2 and groups[0].isdigit():
                    pages = int(groups[0])
                    book_title = groups[1].strip() if groups[1] else None

                # Pattern 2: "read pages X-Y of Book" (page range)
                elif len(groups) >= 3 and groups[0].isdigit() and groups[1].isdigit():
                    start_page = int(groups[0])
                    end_page = int(groups[1])
                    pages = end_page - start_page + 1
                    book_title = groups[2].strip() if groups[2] else None

                # Pattern 3: "finished chapter X of Book" (assume 15 pages per chapter)
                elif len(groups) >= 2 and groups[0].isdigit():
                    chapter = int(groups[0])
                    pages = 15  # Default pages per chapter
                    book_title = groups[1].strip() if groups[1] else None
                    confidence = (
                        cls.LOW_CONFIDENCE
                    )  # Lower confidence for estimated pages

                if pages and pages > 0 and book_title and len(book_title) > 0:
                    # Clean up book title
                    book_title = book_title.rstrip(".,!?")

                    # Higher confidence if book title is substantial
                    if len(book_title) > 3:
                        confidence = cls.HIGH_CONFIDENCE

                    return (
                        ParsedIntent(
                            intent="ADD_READING",
                            version=1,
                            confidence=confidence,
                            source="rule",
                            payload={
                                "book_title": book_title,
                                "pages": pages,
                                "read_on": today.isoformat(),
                            },
                        ),
                        confidence,
                    )

        return None

    @classmethod
    def parse_show_progress(cls, text: str) -> Optional[Tuple[ParsedIntent, float]]:
        """Parse SHOW_BOOK_PROGRESS intent with confidence score."""
        for pattern in cls.PROGRESS_PATTERNS:
            match = re.search(pattern, cls.normalize(text), re.IGNORECASE)
            if match:
                book_title = match.group(1).strip().rstrip(".,!?")

                if book_title and len(book_title) > 1:
                    # Higher confidence for explicit progress queries
                    confidence = (
                        cls.HIGH_CONFIDENCE
                        if len(book_title) > 3
                        else cls.MEDIUM_CONFIDENCE
                    )

                    return (
                        ParsedIntent(
                            intent="SHOW_BOOK_PROGRESS",
                            version=1,
                            confidence=confidence,
                            source="rule",
                            payload={"book_title": book_title},
                        ),
                        confidence,
                    )

        return None

    @classmethod
    def parse_conversation(cls, text: str) -> Optional[Tuple[ParsedIntent, float]]:
        normalized = cls.normalize(text)

        if cls.matches_pattern(text, cls.GREETING_PATTERNS):
            return (
                ParsedIntent(
                    intent="CONVERSATION",
                    version=1,
                    confidence=cls.HIGH_CONFIDENCE,
                    source="rule",
                    payload={"category": "greeting"},
                ),
                cls.HIGH_CONFIDENCE,
            )

        if cls.matches_pattern(text, cls.THANKS_PATTERNS):
            return (
                ParsedIntent(
                    intent="CONVERSATION",
                    version=1,
                    confidence=cls.HIGH_CONFIDENCE,
                    source="rule",
                    payload={"category": "thanks"},
                ),
                cls.HIGH_CONFIDENCE,
            )

        if cls.matches_pattern(text, cls.GOODBYE_PATTERNS):
            return (
                ParsedIntent(
                    intent="CONVERSATION",
                    version=1,
                    confidence=cls.HIGH_CONFIDENCE,
                    source="rule",
                    payload={"category": "goodbye"},
                ),
                cls.HIGH_CONFIDENCE,
            )

        if cls.contains_keywords(text, cls.GREETING_KEYWORDS):
            return (
                ParsedIntent(
                    intent="CONVERSATION",
                    version=1,
                    confidence=cls.HIGH_CONFIDENCE,
                    source="rule",
                    payload={"category": "greeting"},
                ),
                cls.HIGH_CONFIDENCE,
            )

        if cls.contains_keywords(text, cls.CAPABILITY_KEYWORDS):
            return (
                ParsedIntent(
                    intent="CONVERSATION",
                    version=1,
                    confidence=cls.HIGH_CONFIDENCE,
                    source="rule",
                    payload={"category": "help"},
                ),
                cls.HIGH_CONFIDENCE,
            )

        if cls.contains_keywords(text, cls.THANKS_KEYWORDS):
            return (
                ParsedIntent(
                    intent="CONVERSATION",
                    version=1,
                    confidence=cls.HIGH_CONFIDENCE,
                    source="rule",
                    payload={"category": "thanks"},
                ),
                cls.HIGH_CONFIDENCE,
            )

        if cls.contains_keywords(text, cls.GOODBYE_KEYWORDS):
            return (
                ParsedIntent(
                    intent="CONVERSATION",
                    version=1,
                    confidence=cls.HIGH_CONFIDENCE,
                    source="rule",
                    payload={"category": "goodbye"},
                ),
                cls.HIGH_CONFIDENCE,
            )

        conversation_indicators = [
            "how to",
            "why should",
            "what is",
            "can you recommend",
            "should i",
            "do you think",
            "tell me about",
            "what about",
        ]

        if cls.contains_keywords(text, conversation_indicators):
            return (
                ParsedIntent(
                    intent="CONVERSATION",
                    version=1,
                    confidence=cls.MEDIUM_CONFIDENCE,
                    source="rule",
                    payload={},
                ),
                cls.MEDIUM_CONFIDENCE,
            )

        return None

    @classmethod
    def parse(cls, message: str, today: date) -> Optional[Tuple[ParsedIntent, float]]:

        result = cls.parse_conversation(message)
        if result:
            return result

        result = cls.parse_add_reading(message, today)
        if result:
            return result

        result = cls.parse_show_progress(message)
        if result:
            return result

        return None


async def parse_intent(
    message: str, context: Optional[dict] = None, today: Optional[date] = None
) -> ParsedIntent:
    if today is None:
        today = date.today()

    rule_result = RuleBasedIntentParser.parse(message, today)

    if rule_result:
        intent, confidence = rule_result
        logger.info(
            f"Rule-based parser: intent={intent.intent}, confidence={confidence:.2f}, source={intent.source}"
        )

        if confidence >= RuleBasedIntentParser.HIGH_CONFIDENCE:
            logger.info("Using rule-based result (high confidence)")
            return intent

        if (
            confidence >= RuleBasedIntentParser.MEDIUM_CONFIDENCE
            and intent.intent == "CONVERSATION"
        ):
            logger.info(
                "Using rule-based result (conversation with medium+ confidence)"
            )
            return intent

        if confidence >= RuleBasedIntentParser.MEDIUM_CONFIDENCE:
            logger.info("Using rule-based result (medium confidence)")
            return intent

    logger.info("Falling back to LLM parser")
    try:
        return await _parse_intent_with_llm(message, context, today)
    except Exception as e:
        if rule_result:
            logger.warning(f"LLM parser failed, using rule-based result: {e}")
            return rule_result[0]
        raise


async def _parse_intent_with_llm(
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

            # Extract envelope fields from LLM response
            version = parsed.get("version", 1)
            confidence = parsed.get("confidence")
            payload = parsed.get("payload", {})

            # Validate confidence score
            if confidence is None or not (0.0 <= confidence <= 1.0):
                logger.warning(
                    f"LLM returned invalid confidence: {confidence}, defaulting to 0.5"
                )
                confidence = 0.5

            result = ParsedIntent(
                intent=intent_type,
                version=version,
                confidence=confidence,
                source="llm",
                payload=payload,
            )

            logger.info(
                f"LLM parser: intent={result.intent}, confidence={result.confidence:.2f}, source={result.source}"
            )

            return result

    except httpx.RequestError as e:
        logger.error(f"Request error calling LLM API: {str(e)}")
        raise IntentParseError(f"Failed to reach AI service: {str(e)}")
