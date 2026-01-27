import re
from datetime import datetime, timedelta
from app.domain import Intent, IntentType
from .base_parser import IntentParser
from .conversation_parser import ConversationParser


class RuleBasedIntentParser(IntentParser):
    def __init__(self):
        self.conversation_parser = ConversationParser()

    async def parse(self, message: str) -> Intent:
        normalized = message.lower().strip()

        conversation_intent = self.conversation_parser.parse(normalized)
        if conversation_intent.confidence > 0.0:
            return conversation_intent

        return Intent(type=IntentType.UNKNOWN, confidence=0.0, entities={})
