from enum import Enum
from dataclasses import dataclass
from typing import Any


class IntentType(str, Enum):
    ADD_READING = "ADD_READING"
    SHOW_BOOK_PROGRESS = "SHOW_BOOK_PROGRESS"
    CONVERSATION = "CONVERSATION"
    UNKNOWN = "UNKNOWN"


@dataclass
class Intent:
    type: IntentType
    confidence: float
    entities: dict[str, Any]

    def is_confident(self, threshold: float = 0.6) -> bool:
        return self.confidence >= threshold

    def to_dict(self) -> dict:
        return {
            "type": self.type.value,
            "confidence": self.confidence,
            "entities": self.entities,
        }
