import logging
from functools import cache

from langchain_core.language_models import BaseChatModel
from langchain_openai import ChatOpenAI

from app.config.settings import settings

logger = logging.getLogger(__name__)

_MAX_OUTPUT_TOKENS = 600


@cache
def get_langchain_llm() -> BaseChatModel | None:
    if not settings.openai_api_key:
        logger.warning("No OPENAI_API_KEY found; the chat agent will be unavailable")
        return None

    logger.info("LLM: OpenAI (model=%s)", settings.openai_model)
    # Reasoning models may reject a custom temperature, so send one or the other.
    tuning = (
        {"reasoning_effort": settings.openai_reasoning_effort}
        if settings.openai_reasoning_effort
        else {"temperature": 0}
    )
    return ChatOpenAI(
        api_key=settings.openai_api_key,
        model=settings.openai_model,
        max_tokens=_MAX_OUTPUT_TOKENS,
        streaming=True,
        **tuning,
    )
