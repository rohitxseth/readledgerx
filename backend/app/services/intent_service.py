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
        rule_intent = await self.rule_parser.parse(message)
        logger.debug(
            f"[DEBUG-TEMP] Rule parser: type={rule_intent.type.value}, conf={rule_intent.confidence:.2f}"
        )

        if rule_intent.type == IntentType.CONVERSATION and rule_intent.is_confident(
            CONFIDENCE_THRESHOLD
        ):
            logger.info(
                f"Simple keyword detected: {rule_intent.type.value} (confidence: {rule_intent.confidence:.2f})"
            )
            return rule_intent

        if self.llm_parser:
            logger.info("Using LLM parser for message analysis")
            llm_intent = await self.llm_parser.parse(message, chat_history or [])
            logger.info(
                f"LLM parsed intent: {llm_intent.type.value} (confidence: {llm_intent.confidence:.2f})"
            )
            return llm_intent

        logger.warning("No LLM parser available - returning unknown intent")
        return Intent(
            type=IntentType.UNKNOWN,
            confidence=0.0,
            entities={"error": "LLM parser not available"},
        )
