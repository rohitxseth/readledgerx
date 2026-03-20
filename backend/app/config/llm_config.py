import os
import logging

logger = logging.getLogger(__name__)


# =====================================================================
# LangChain LLM (used by the router agent / tool-calling architecture)
# =====================================================================

_langchain_llm = None


def get_langchain_llm():
    """Return a LangChain chat model configured from environment variables.

    Supports Azure OpenAI and OpenAI. Returns None if no credentials are set.
    The instance is lazily created and cached.
    """
    global _langchain_llm
    if _langchain_llm is not None:
        return _langchain_llm

    azure_endpoint = os.getenv("AZURE_OPENAI_ENDPOINT")
    azure_api_key = os.getenv("AZURE_OPENAI_API_KEY")
    azure_deployment = os.getenv("AZURE_OPENAI_DEPLOYMENT")
    azure_api_version = os.getenv("AZURE_OPENAI_API_VERSION", "2024-02-15-preview")
    openai_key = os.getenv("OPENAI_API_KEY")
    temperature = float(os.getenv("LLM_TEMPERATURE", "0"))

    if azure_endpoint and azure_api_key and azure_deployment:
        from langchain_openai import AzureChatOpenAI

        _langchain_llm = AzureChatOpenAI(
            openai_api_version=azure_api_version,
            azure_endpoint=azure_endpoint,
            api_key=azure_api_key,
            azure_deployment=azure_deployment,
            model_name=azure_deployment,
            temperature=temperature,
            streaming=True,
        )
        logger.info("LangChain LLM: Azure OpenAI (deployment=%s)", azure_deployment)
        return _langchain_llm

    if openai_key and openai_key.startswith("sk-"):
        from langchain_openai import ChatOpenAI

        model = os.getenv("OPENAI_MODEL", "gpt-4")
        _langchain_llm = ChatOpenAI(
            api_key=openai_key,
            model=model,
            temperature=temperature,
            streaming=True,
        )
        logger.info("LangChain LLM: OpenAI (model=%s)", model)
        return _langchain_llm

    logger.warning("No LLM credentials found — router agent will be unavailable")
    return None
