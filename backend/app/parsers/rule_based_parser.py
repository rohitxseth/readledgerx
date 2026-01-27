from app.domain import Intent, IntentType
from .conversation_parser import ConversationParser


class RuleBasedIntentParser:
    """Simple rule-based parser that only handles basic conversation intents."""

    def __init__(self):
        self.conversation_parser = ConversationParser()

    async def parse(self, message: str) -> Intent:
        conversation_intent = self.conversation_parser.parse(message)
        if conversation_intent.confidence > 0.0:
            return conversation_intent

        return Intent(type=IntentType.UNKNOWN, confidence=0.0, entities={})
