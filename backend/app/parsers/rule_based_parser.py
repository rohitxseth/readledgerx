import re
from datetime import datetime, timedelta
from app.domain import Intent, IntentType
from .base_parser import IntentParser
from .conversation_parser import ConversationParser
from .reading_parser import ReadingParser


class RuleBasedIntentParser(IntentParser):
    def __init__(self):
        self.conversation_parser = ConversationParser()
        self.reading_parser = ReadingParser()

    async def parse(self, message: str) -> Intent:
        normalized = message.lower().strip()

        conversation_intent = self.conversation_parser.parse(normalized)
        if conversation_intent.confidence > 0.0:
            return conversation_intent

        reading_intent = self.reading_parser.parse_add_reading(normalized)
        if reading_intent.type == IntentType.ADD_READING:
            return reading_intent

        progress_intent = self.reading_parser.parse_progress(normalized)
        if progress_intent.type == IntentType.SHOW_BOOK_PROGRESS:
            return progress_intent

        return Intent(type=IntentType.UNKNOWN, confidence=0.3, entities={})
