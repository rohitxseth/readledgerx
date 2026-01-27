from app.domain import Intent, IntentType, ConversationCategory


class ConversationParser:
    def __init__(self):

        self.simple_keywords = {
            "hi": ConversationCategory.GREETING,
            "hello": ConversationCategory.GREETING,
            "hey": ConversationCategory.GREETING,
            "howdy": ConversationCategory.GREETING,
            "sup": ConversationCategory.GREETING,
            "yo": ConversationCategory.GREETING,
            "hiya": ConversationCategory.GREETING,
            "bye": ConversationCategory.GOODBYE,
            "goodbye": ConversationCategory.GOODBYE,
            "later": ConversationCategory.GOODBYE,
            "ciao": ConversationCategory.GOODBYE,
            "adios": ConversationCategory.GOODBYE,
            "thanks": ConversationCategory.THANKS,
            "thx": ConversationCategory.THANKS,
            "ty": ConversationCategory.THANKS,
            "help": ConversationCategory.HELP,
            "joke": ConversationCategory.JOKE,
        }

    def parse(self, message: str) -> Intent:
        normalized = message.lower().strip()

        if normalized in self.simple_keywords:
            category = self.simple_keywords[normalized]
            return Intent(
                type=IntentType.CONVERSATION,
                confidence=0.95,
                entities={"category": category.value},
            )

        return Intent(type=IntentType.UNKNOWN, confidence=0.0, entities={})
