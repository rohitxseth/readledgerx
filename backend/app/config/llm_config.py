import os
from dataclasses import dataclass
from typing import Optional
import logging

logger = logging.getLogger(__name__)


@dataclass
class LLMConfig:
    api_key: str
    model: str = "gpt-4"
    azure_endpoint: Optional[str] = None
    azure_deployment: Optional[str] = None
    azure_api_version: str = "2024-02-15-preview"
    temperature: float = 0.2
    timeout: float = 15.0

    @property
    def is_azure(self) -> bool:
        return bool(self.azure_endpoint and self.azure_deployment)

    @property
    def endpoint(self) -> str:
        if self.is_azure:
            return f"{self.azure_endpoint.rstrip('/')}/openai/deployments/{self.azure_deployment}/chat/completions?api-version={self.azure_api_version}"
        return "https://api.openai.com/v1/chat/completions"

    @property
    def headers(self) -> dict:
        if self.is_azure:
            return {
                "api-key": self.api_key,
                "Content-Type": "application/json",
            }
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }


def load_llm_config() -> Optional[LLMConfig]:
    azure_endpoint = os.getenv("AZURE_OPENAI_ENDPOINT")
    azure_api_key = os.getenv("AZURE_OPENAI_API_KEY")
    azure_deployment = os.getenv("AZURE_OPENAI_DEPLOYMENT")
    azure_api_version = os.getenv("AZURE_OPENAI_API_VERSION", "2024-02-15-preview")
    openai_key = os.getenv("OPENAI_API_KEY")

    if azure_endpoint and azure_api_key and azure_deployment:
        logger.info(f"Using Azure OpenAI (deployment: {azure_deployment})")
        return LLMConfig(
            api_key=azure_api_key,
            model="gpt-4",
            azure_endpoint=azure_endpoint,
            azure_deployment=azure_deployment,
            azure_api_version=azure_api_version,
        )

    if openai_key and openai_key.startswith("sk-"):
        logger.info("Using OpenAI API")
        return LLMConfig(api_key=openai_key)

    if azure_endpoint or azure_api_key or azure_deployment:
        logger.warning("Incomplete Azure OpenAI configuration - LLM parsing disabled")
    elif openai_key:
        logger.warning("Invalid OPENAI_API_KEY format - LLM parsing disabled")
    else:
        logger.warning("No AI configuration found - LLM parsing disabled")

    return None
