from app.domain import Intent, IntentType, ConversationCategory


KEYWORD_MAP = {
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


class ConversationParser:
    def parse(self, message: str) -> Intent:
        normalized = message.lower().strip()

        if normalized in KEYWORD_MAP:
            category = KEYWORD_MAP[normalized]
            return Intent(
                type=IntentType.CONVERSATION,
                entities={"category": category.value},
            )

        return Intent(type=IntentType.UNKNOWN, entities={})
