import re
from app.domain import Intent, IntentType
import json
import os


class ConversationParser:
    def __init__(self):
        self.keywords = self._load_keywords()

    def _load_keywords(self) -> dict:
        config_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "config",
            "data",
            "conversation_keywords.json",
        )
        with open(config_path, "r") as f:
            return json.load(f)

    def parse(self, message: str) -> Intent:
        normalized = message.lower().strip()

        for category, keywords in self.keywords.items():
            if any(keyword in normalized for keyword in keywords):
                return Intent(
                    type=IntentType.CONVERSATION,
                    confidence=0.9,
                    entities={"category": category.replace("_keywords", "")},
                )

        return Intent(type=IntentType.UNKNOWN, confidence=0.0, entities={})
