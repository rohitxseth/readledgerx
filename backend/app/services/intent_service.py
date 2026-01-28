from app.parsers import RuleBasedIntentParser, LLMIntentParser
from app.config.llm_config import load_llm_config
from app.domain import Intent, IntentType
from app.core.constants import CONFIDENCE_THRESHOLD
import logging

logger = logging.getLogger(__name__)


class IntentService:
    def __init__(self):
        self.rule_parser = RuleBasedIntentParser()

        llm_config = load_llm_config()
        self.llm_parser = LLMIntentParser(llm_config) if llm_config else None

    async def parse_intent(
        self, message: str, chat_history: list[dict] = None
    ) -> Intent:
        # TEMP DEBUG: Log intent parsing start
        logger.debug(f"🔎 parse_intent called with message: '{message}'")
        logger.debug(f"Chat history provided: {chat_history is not None}")
        logger.debug(f"Confidence threshold: {CONFIDENCE_THRESHOLD}")

        logger.debug("Attempting rule-based parsing...")
        rule_intent = await self.rule_parser.parse(message)
        # TEMP DEBUG: Log rule parser result
        logger.debug(
            f"Rule parser result - Type: {rule_intent.type.value}, Confidence: {rule_intent.confidence:.3f}"
        )
        logger.debug(f"Rule parser entities: {rule_intent.entities}")

        if rule_intent.type == IntentType.CONVERSATION and rule_intent.is_confident(
            CONFIDENCE_THRESHOLD
        ):
            logger.info(
                f"Simple keyword detected: {rule_intent.type.value} (confidence: {rule_intent.confidence:.2f})"
            )
            logger.debug("✓ Using rule-based intent (high confidence conversation)")
            return rule_intent

        # TEMP DEBUG: Check LLM parser availability
        logger.debug(f"LLM parser available: {self.llm_parser is not None}")

        if self.llm_parser:
            logger.info("Using LLM parser for message analysis")
            logger.debug(f"Passing {len(chat_history or [])} history messages to LLM")

            llm_intent = await self.llm_parser.parse(message, chat_history or [])

            # TEMP DEBUG: Log LLM parser result details
            logger.debug(f"LLM parser result - Type: {llm_intent.type.value}")
            logger.debug(f"LLM confidence: {llm_intent.confidence:.3f}")
            logger.debug(f"LLM entities: {llm_intent.entities}")

            logger.info(
                f"LLM parsed intent: {llm_intent.type.value} (confidence: {llm_intent.confidence:.2f})"
            )
            logger.debug("✓ Using LLM-parsed intent")
            return llm_intent

        logger.warning("No LLM parser available - returning unknown intent")
        logger.debug("⚠️ Falling back to UNKNOWN intent")
        return Intent(
            type=IntentType.UNKNOWN,
            confidence=0.0,
            entities={"error": "LLM parser not available"},
        )
