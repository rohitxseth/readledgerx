from enum import Enum
from dataclasses import dataclass
from typing import Any, Optional


class IntentType(str, Enum):
    ADD_READING = "ADD_READING"
    SHOW_BOOK_PROGRESS = "SHOW_BOOK_PROGRESS"
    CONVERSATION = "CONVERSATION"
    UNKNOWN = "UNKNOWN"


class ConversationCategory(str, Enum):
    GREETING = "greeting"
    GOODBYE = "goodbye"
    THANKS = "thanks"
    HOW_ARE_YOU = "how_are_you"
    CAPABILITY = "capability"
    HELP = "help"
    JOKE = "joke"
    COMPLIMENT = "compliment"
    WEATHER = "weather"
    NAME = "name"
    AGE = "age"
    OTHER = "other"


@dataclass
class Intent:
    type: IntentType
    confidence: float
    entities: dict[str, Any]

    def is_confident(self, threshold: float = 0.6) -> bool:
        return self.confidence >= threshold

    @property
    def conversation_category(self) -> Optional[ConversationCategory]:
        """Get the conversation category if this is a conversation intent."""
        if self.type != IntentType.CONVERSATION:
            return None

        category_str = self.entities.get("category")
        if not category_str:
            return ConversationCategory.OTHER

        try:
            return ConversationCategory(category_str)
        except ValueError:
            return ConversationCategory.OTHER

    def to_dict(self) -> dict:
        return {
            "type": self.type.value,
            "confidence": self.confidence,
            "entities": self.entities,
        }
