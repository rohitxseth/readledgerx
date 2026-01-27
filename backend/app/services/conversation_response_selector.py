import json
import os
import random
from app.domain import Intent, IntentType, ConversationCategory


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

        category = intent.conversation_category
        if not category:
            category = ConversationCategory.OTHER

        response_list = self.responses.get(
            category.value, self.responses.get("other", [])
        )

        if not response_list:
            return "I'm not sure how to respond to that."

        return random.choice(response_list)
