import httpx
import json
import os
import logging
from app.domain import Intent, IntentType, ConversationCategory
from .base_parser import IntentParser

logger = logging.getLogger(__name__)


class LLMIntentParser(IntentParser):
    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4",
        azure_endpoint: str = None,
        azure_deployment: str = None,
        azure_api_version: str = None,
    ):
        self.api_key = api_key
        self.model = model
        self.azure_endpoint = azure_endpoint
        self.azure_deployment = azure_deployment
        self.azure_api_version = azure_api_version
        self.is_azure = bool(azure_endpoint and azure_deployment)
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
            # Construct endpoint and headers based on provider
            if self.is_azure:
                # Azure OpenAI endpoint format
                endpoint = f"{self.azure_endpoint.rstrip('/')}/openai/deployments/{self.azure_deployment}/chat/completions?api-version={self.azure_api_version}"
                headers = {
                    "api-key": self.api_key,
                    "Content-Type": "application/json",
                }
            else:
                # Standard OpenAI endpoint
                endpoint = "https://api.openai.com/v1/chat/completions"
                headers = {
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                }

            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.post(
                    endpoint,
                    headers=headers,
                    json={
                        "model": self.model,
                        "messages": [
                            {"role": "system", "content": self.system_prompt},
                            {"role": "user", "content": message},
                        ],
                        "temperature": 0.2,
                        "response_format": {"type": "json_object"},
                    },
                )
                response.raise_for_status()
                data = response.json()
                content = data["choices"][0]["message"]["content"]

                logger.info(f"LLM response: {content}")
                result = json.loads(content)

                intent_type_str = result.get("intent", "UNKNOWN")
                try:
                    intent_type = IntentType[intent_type_str]
                except (KeyError, ValueError):
                    logger.warning(f"Invalid intent type from LLM: {intent_type_str}")
                    intent_type = IntentType.UNKNOWN

                confidence = float(result.get("confidence", 0.0))
                confidence = max(0.0, min(1.0, confidence))

                entities = result.get("entities", {})

                if intent_type == IntentType.CONVERSATION:
                    category = entities.get("category")
                    if not category:
                        category = result.get("conversation_category")

                    if category:
                        try:
                            ConversationCategory(category)
                            entities["category"] = category
                        except ValueError:
                            logger.warning(f"Invalid conversation category: {category}")
                            entities["category"] = ConversationCategory.OTHER.value
                    else:
                        entities["category"] = ConversationCategory.OTHER.value

                return Intent(
                    type=intent_type, confidence=confidence, entities=entities
                )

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
