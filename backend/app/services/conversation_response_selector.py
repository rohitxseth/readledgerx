import json
import os
import random
from app.domain import Intent, IntentType


class ConversationResponseSelector:
    def __init__(self):
        self.responses = self._load_responses()

    def _load_responses(self) -> dict:
        responses_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "config",
            "data",
            "conversation_responses.json",
        )
        with open(responses_path, "r") as f:
            return json.load(f)

    def select_response(self, intent: Intent) -> str:
        if intent.type != IntentType.CONVERSATION:
            return "I'm not sure how to respond to that."

        category = intent.entities.get("category", "other")
        response_list = self.responses.get(category, self.responses["other"])
        return random.choice(response_list)
