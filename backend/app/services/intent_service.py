from sqlalchemy.ext.asyncio import AsyncConnection
from app.parsers import RuleBasedIntentParser, LLMIntentParser
from app.domain import Intent, IntentType
from app.core.constants import CONFIDENCE_THRESHOLD
import os


class IntentService:
    def __init__(self):
        self.rule_parser = RuleBasedIntentParser()
        openai_key = os.getenv("OPENAI_API_KEY")
        self.llm_parser = LLMIntentParser(openai_key) if openai_key else None

    async def parse_intent(self, message: str) -> Intent:
        rule_intent = await self.rule_parser.parse(message)

        if rule_intent.is_confident(CONFIDENCE_THRESHOLD):
            return rule_intent

        if self.llm_parser:
            llm_intent = await self.llm_parser.parse(message)
            if llm_intent.is_confident(CONFIDENCE_THRESHOLD):
                return llm_intent

        return rule_intent
