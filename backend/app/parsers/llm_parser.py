import httpx
import json
import os
from app.domain import Intent, IntentType
from .base_parser import IntentParser


class LLMIntentParser(IntentParser):
    def __init__(self, api_key: str, model: str = "gpt-4"):
        self.api_key = api_key
        self.model = model
        self.system_prompt = self._load_prompt()

    def _load_prompt(self) -> str:
        prompt_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "config",
            "data",
            "llm_intent_prompt.txt",
        )
        with open(prompt_path, "r") as f:
            return f.read()

    async def parse(self, message: str) -> Intent:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": self.model,
                        "messages": [
                            {"role": "system", "content": self.system_prompt},
                            {"role": "user", "content": message},
                        ],
                        "temperature": 0.3,
                    },
                )
                response.raise_for_status()
                data = response.json()
                content = data["choices"][0]["message"]["content"]
                result = json.loads(content)

                intent_type = IntentType[result["intent"]]
                confidence = float(result["confidence"])
                entities = result.get("entities", {})

                return Intent(
                    type=intent_type, confidence=confidence, entities=entities
                )

        except Exception:
            return Intent(type=IntentType.UNKNOWN, confidence=0.0, entities={})
