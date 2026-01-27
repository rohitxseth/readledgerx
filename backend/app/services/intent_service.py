from sqlalchemy.ext.asyncio import AsyncConnection
from app.parsers import RuleBasedIntentParser, LLMIntentParser
from app.domain import Intent, IntentType
from app.core.constants import CONFIDENCE_THRESHOLD
import os
import logging

logger = logging.getLogger(__name__)


class IntentService:
    def __init__(self):
        self.rule_parser = RuleBasedIntentParser()
        openai_key = os.getenv("OPENAI_API_KEY")
        self.llm_parser = LLMIntentParser(openai_key) if openai_key else None

    async def parse_intent(self, message: str) -> Intent:
        rule_intent = await self.rule_parser.parse(message)

        if rule_intent.type == IntentType.CONVERSATION and rule_intent.is_confident(
            CONFIDENCE_THRESHOLD
        ):
            logger.info(
                f"Simple keyword detected: {rule_intent.type.value} (confidence: {rule_intent.confidence:.2f})"
            )
            return rule_intent

        if self.llm_parser:
            logger.info("Using LLM parser for message analysis")
            llm_intent = await self.llm_parser.parse(message)
            logger.info(
                f"LLM parsed intent: {llm_intent.type.value} (confidence: {llm_intent.confidence:.2f})"
            )
            return llm_intent

        logger.warning("No LLM parser available, returning unknown intent")
        return Intent(type=IntentType.UNKNOWN, confidence=0.0, entities={})
