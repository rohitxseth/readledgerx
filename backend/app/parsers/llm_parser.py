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
        # TEMP DEBUG: Log LLM parsing start
        logger.debug(f"🤖 LLM parse called")
        logger.debug(f"Message: '{message}'")
        logger.debug(f"Model: {self.config.model}")
        logger.debug(f"Endpoint: {self.config.endpoint}")
        logger.debug(f"Temperature: {self.config.temperature}")
        logger.debug(f"Timeout: {self.config.timeout}")

        try:
            messages = [{"role": "system", "content": self.system_prompt}]
            logger.debug(f"System prompt length: {len(self.system_prompt)} chars")

            if chat_history:
                for idx, msg in enumerate(chat_history):
                    messages.append({"role": msg["role"], "content": msg["content"]})
                    logger.debug(
                        f"  History[{idx}]: {msg['role']} - {len(msg['content'])} chars"
                    )
                logger.info(
                    f"Including {len(chat_history)} previous messages as context"
                )
            else:
                logger.debug("No chat history provided")

            messages.append({"role": "user", "content": message})
            logger.debug(f"Total messages in request: {len(messages)}")

            # TEMP DEBUG: Log API call
            logger.debug("Sending request to LLM API...")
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
                # TEMP DEBUG: Log API response
                logger.debug(f"LLM API Status Code: {response.status_code}")
                logger.debug(f"Response headers: {dict(response.headers)}")

                response.raise_for_status()
                response_json = response.json()
                logger.debug(f"Full LLM response: {response_json}")

                content = response_json["choices"][0]["message"]["content"]
                logger.info(f"LLM response: {content}")
                logger.debug(f"Content length: {len(content)} chars")

                logger.debug("Parsing LLM response...")
                parsed_intent = self._parse_llm_response(content)
                logger.debug(f"✓ LLM response parsed successfully")
                return parsed_intent

        except httpx.HTTPStatusError as e:
            # TEMP DEBUG: Enhanced error logging
            logger.error(f"❌ OpenAI API HTTP error: {e.response.status_code}")
            logger.debug(f"Error response text: {e.response.text}")
            logger.debug(f"Error request URL: {e.request.url}")
            logger.error(
                f"OpenAI API error: {e.response.status_code} - {e.response.text}"
            )
            return Intent(type=IntentType.UNKNOWN, confidence=0.0, entities={})
        except json.JSONDecodeError as e:
            # TEMP DEBUG: Enhanced JSON error logging
            logger.error(f"❌ JSON decode error: {str(e)}")
            logger.debug(
                f"Failed to parse content: {content if 'content' in locals() else 'N/A'}"
            )
            logger.error(f"Failed to parse LLM response as JSON: {e}")
            return Intent(type=IntentType.UNKNOWN, confidence=0.0, entities={})
        except Exception as e:
            # TEMP DEBUG: Enhanced general error logging
            logger.error(f"❌ Unexpected LLM parsing error: {str(e)}")
            logger.debug(f"Error type: {type(e).__name__}")
            logger.debug(f"Error details: {e}", exc_info=True)
            logger.error(f"LLM parsing error: {str(e)}")
            return Intent(type=IntentType.UNKNOWN, confidence=0.0, entities={})

    def _parse_llm_response(self, content: str) -> Intent:
        # TEMP DEBUG: Log parsing of LLM response
        logger.debug("Parsing JSON content from LLM...")
        result = json.loads(content)
        logger.debug(f"Parsed JSON keys: {list(result.keys())}")

        intent_str = result.get("intent", "UNKNOWN")
        logger.debug(f"Raw intent string: '{intent_str}'")
        intent_type = self._extract_intent_type(intent_str)
        logger.debug(f"Extracted intent type: {intent_type.value}")

        raw_confidence = result.get("confidence", 0.0)
        logger.debug(f"Raw confidence value: {raw_confidence}")
        confidence = max(0.0, min(1.0, float(raw_confidence)))
        logger.debug(f"Normalized confidence: {confidence:.3f}")

        entities = result.get("entities", {})
        logger.debug(f"Entities extracted: {entities}")

        if intent_type == IntentType.CONVERSATION:
            logger.debug("Intent is CONVERSATION, extracting category...")
            category_raw = entities.get("category") or result.get(
                "conversation_category"
            )
            logger.debug(f"Raw category: '{category_raw}'")
            entities["category"] = self._extract_conversation_category(category_raw)
            logger.debug(f"Extracted category: {entities['category']}")

        logger.debug(
            f"Final intent: {intent_type.value}, conf: {confidence:.3f}, entities: {entities}"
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
