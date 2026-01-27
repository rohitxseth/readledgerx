import re
from app.domain import Intent, IntentType, ConversationCategory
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

        matches = []

        for category_key, keywords in self.keywords.items():

            category_name = category_key.replace("_keywords", "")

            try:
                category = ConversationCategory(category_name)
            except ValueError:
                continue

            score = self._smart_match(normalized, keywords)
            if score > 0:
                matches.append((category, score))

        matches.sort(key=lambda x: x[1], reverse=True)

        if matches:
            best_category, best_score = matches[0]
            confidence = min(0.95, 0.7 + (best_score * 0.05))

            return Intent(
                type=IntentType.CONVERSATION,
                confidence=confidence,
                entities={"category": best_category.value},
            )

        return Intent(type=IntentType.UNKNOWN, confidence=0.0, entities={})

    def _smart_match(self, message: str, keywords: list[str]) -> float:
        score = 0.0

        for keyword in keywords:
            keyword_lower = keyword.lower()

            if message == keyword_lower:
                score += 5.0
            elif message.startswith(keyword_lower):
                score += 4.0
            elif message.endswith(keyword_lower):
                score += 3.0
            elif keyword_lower in message:
                pattern = r"\b" + re.escape(keyword_lower) + r"\b"
                if re.search(pattern, message):
                    score += 2.5
                else:
                    score += 2.0

                if " " in keyword_lower:
                    words = keyword_lower.split()
                    if all(word in message for word in words):
                        score += 2.0

        return score
