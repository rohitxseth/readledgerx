from enum import Enum
from dataclasses import dataclass
from typing import Any, Optional


class IntentType(str, Enum):
    START_TRACKING = "START_TRACKING"
    MODIFY_PROGRESS = "MODIFY_PROGRESS"
    SHOW_PROGRESS = "SHOW_PROGRESS"
    SHOW_BOOK = "SHOW_BOOK"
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
    entities: dict[str, Any]

    @property
    def conversation_category(self) -> Optional[ConversationCategory]:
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
            "entities": self.entities,
        }
