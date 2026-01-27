from sqlalchemy.ext.asyncio import AsyncConnection
from app.parsers import RuleBasedIntentParser, LLMIntentParser
from app.domain import Intent, IntentType
from app.core.constants import CONFIDENCE_THRESHOLD
import os
import logging

logger = logging.getLogger(__name__)


class IntentService:
    def __init__(self):
        self.rule_parser = RuleBasedIntentParser()
        
        # Check for Azure OpenAI configuration first
        azure_endpoint = os.getenv("AZURE_OPENAI_ENDPOINT")
        azure_api_key = os.getenv("AZURE_OPENAI_API_KEY")
        azure_deployment = os.getenv("AZURE_OPENAI_DEPLOYMENT")
        azure_api_version = os.getenv("AZURE_OPENAI_API_VERSION", "2024-02-15-preview")
        
        # Check for standard OpenAI configuration
        openai_key = os.getenv("OPENAI_API_KEY")

        # Initialize LLM parser based on available configuration
        if azure_endpoint and azure_api_key and azure_deployment:
            # Use Azure OpenAI
            self.llm_parser = LLMIntentParser(
                api_key=azure_api_key,
                model="gpt-4",  # This will be ignored for Azure (uses deployment instead)
                azure_endpoint=azure_endpoint,
                azure_deployment=azure_deployment,
                azure_api_version=azure_api_version,
            )
            logger.info(f"Azure OpenAI LLM parser initialized (deployment: {azure_deployment})")
        elif openai_key and openai_key.startswith("sk-"):
            # Use standard OpenAI
            self.llm_parser = LLMIntentParser(openai_key)
            logger.info("OpenAI LLM parser initialized successfully")
        else:
            # No valid configuration found
            self.llm_parser = None
            if azure_endpoint or azure_api_key or azure_deployment:
                logger.warning(
                    "Incomplete Azure OpenAI configuration - LLM parsing disabled. "
                    "Ensure AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_API_KEY, and AZURE_OPENAI_DEPLOYMENT are all set."
                )
            elif openai_key:
                logger.warning(
                    "Invalid OPENAI_API_KEY format - LLM parsing disabled. "
                    "Key should start with 'sk-' or use Azure OpenAI configuration."
                )
            else:
                logger.warning(
                    "No AI configuration found - LLM parsing disabled. "
                    "Set either OpenAI or Azure OpenAI credentials in .env file."
                )

    async def parse_intent(self, message: str) -> Intent:
        rule_intent = await self.rule_parser.parse(message)

        if rule_intent.type == IntentType.CONVERSATION and rule_intent.is_confident(
            CONFIDENCE_THRESHOLD
        ):
            logger.info(
                f"Simple keyword detected: {rule_intent.type.value} (confidence: {rule_intent.confidence:.2f})"
            )
            return rule_intent

        if self.llm_parser:
            logger.info("Using LLM parser for message analysis")
            llm_intent = await self.llm_parser.parse(message)
            logger.info(
                f"LLM parsed intent: {llm_intent.type.value} (confidence: {llm_intent.confidence:.2f})"
            )
            return llm_intent

        logger.warning(
            "No LLM parser available - returning unknown intent. Please configure OPENAI_API_KEY."
        )
        return Intent(
            type=IntentType.UNKNOWN,
            confidence=0.0,
            entities={"error": "LLM parser not available"},
        )
