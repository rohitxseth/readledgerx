from app.domain import Intent, IntentType
from .conversation_parser import ConversationParser


class RuleBasedIntentParser:
    def __init__(self):
        self.conversation_parser = ConversationParser()

    async def parse(self, message: str) -> Intent:
        conversation_intent = self.conversation_parser.parse(message)
        if conversation_intent.type != IntentType.UNKNOWN:
            return conversation_intent

        return Intent(type=IntentType.UNKNOWN, entities={})
