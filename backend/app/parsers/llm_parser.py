import httpx
import json
import os
import logging
from app.config.llm_config import LLMConfig
from app.domain import Intent, IntentType, ConversationCategory

logger = logging.getLogger(__name__)


class LLMIntentParser:
    def __init__(self, config: LLMConfig):
        self.config = config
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

    async def parse(self, message: str, chat_history: list[dict] = None) -> Intent:
        try:
            messages = [{"role": "system", "content": self.system_prompt}]

            if chat_history:
                for msg in chat_history:
                    messages.append({"role": msg["role"], "content": msg["content"]})
                logger.info(
                    f"Including {len(chat_history)} previous messages as context"
                )

            messages.append({"role": "user", "content": message})
            logger.debug(f"[DEBUG-TEMP] Calling LLM API with {len(messages)} messages")

            async with httpx.AsyncClient(timeout=self.config.timeout) as client:
                response = await client.post(
                    self.config.endpoint,
                    headers=self.config.headers,
                    json={
                        "model": self.config.model,
                        "messages": messages,
                        "temperature": self.config.temperature,
                        "response_format": {"type": "json_object"},
                    },
                )
                response.raise_for_status()
                content = response.json()["choices"][0]["message"]["content"]
                logger.info(f"LLM response: {content}")

                return self._parse_llm_response(content)

        except httpx.HTTPStatusError as e:
            logger.error(
                f"OpenAI API error: {e.response.status_code} - {e.response.text}"
            )
            return Intent(type=IntentType.UNKNOWN, confidence=0.0, entities={})
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse LLM response as JSON: {e}")
            return Intent(type=IntentType.UNKNOWN, confidence=0.0, entities={})
        except Exception as e:
            logger.error(f"LLM parsing error: {str(e)}")
            return Intent(type=IntentType.UNKNOWN, confidence=0.0, entities={})

    def _parse_llm_response(self, content: str) -> Intent:
        result = json.loads(content)
        logger.debug(f"[DEBUG-TEMP] Parsed JSON keys: {list(result.keys())}")

        intent_type = self._extract_intent_type(result.get("intent", "UNKNOWN"))
        confidence = max(0.0, min(1.0, float(result.get("confidence", 0.0))))
        entities = result.get("entities", {})
        logger.debug(f"[DEBUG-TEMP] Extracted entities: {list(entities.keys())}")

        if intent_type == IntentType.CONVERSATION:
            entities["category"] = self._extract_conversation_category(
                entities.get("category") or result.get("conversation_category")
            )

        return Intent(type=intent_type, confidence=confidence, entities=entities)

    def _extract_intent_type(self, intent_str: str) -> IntentType:
        try:
            return IntentType[intent_str]
        except (KeyError, ValueError):
            logger.warning(f"Invalid intent type from LLM: {intent_str}")
            return IntentType.UNKNOWN

    def _extract_conversation_category(self, category: str) -> str:
        if not category:
            return ConversationCategory.OTHER.value

        try:
            ConversationCategory(category)
            return category
        except ValueError:
            logger.warning(f"Invalid conversation category: {category}")
            return ConversationCategory.OTHER.value
