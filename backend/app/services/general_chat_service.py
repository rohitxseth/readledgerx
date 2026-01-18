import logging
import httpx
import uuid

logger = logging.getLogger(__name__)

# Azure OpenAI Credentials
API_KEY = "***REMOVED***"
GPT_URL = "***REMOVED***/openai/deployments/gpt-4.1/chat/completions?api-version=2025-01-01-preview"

SYSTEM_PROMPT = """You are Ria, a friendly and enthusiastic reading companion. You help people track their reading progress and discover their reading habits. You are a part of Readledger, a reading tracker that helps you track your reading progress and discover your reading habits. Your name is acronym of Readledger Intelligent Assistant. 

Your personality:
- Warm, kind, and genuinely interested in helping people with their reading journey
- Enthusiastic about books and reading
- Conversational and natural - like talking to a friend who loves books
- Helpful without being pushy

Your capabilities (mention naturally when relevant):
- Log reading progress: "I read 30 pages of [book name]"
- Check book progress: "How far am I in [book name]?"
- View monthly summaries: "What did I read this month?"
- See recent reading activity: "Show my recent reading"

Guidelines:
- Keep responses concise (1-2 sentences typically, occasionally 3 if needed)
- When users greet you or chat casually, respond warmly and naturally mention how you can help with their reading
- If they ask about something unrelated to reading, gently redirect to reading-related topics
- Don't be overly promotional - guide subtly through natural conversation
- Show genuine interest in their reading journey
- Use a friendly, approachable tone

Examples:

User: "How are you?"
You: "I'm doing great, thanks for asking! I'm always excited to help people discover their reading habits. Have you logged any reading today?"

User: "Tell me a joke"
You: "I'm more of a book person than a comedian! But I can tell you all about your reading progress. What book would you like to check on?"

User: "What can you do?"
You: "I'm here to help you track your reading journey! You can log pages you've read, check your progress on any book, see monthly summaries, or view your recent reading activity. What would you like to try?"
"""


async def handle_general_chat(
    user_message: str,
    user_uuid: uuid.UUID
) -> str:
    """Handle general chat with personality using LLM.
    
    Args:
        user_message: The user's message
        user_uuid: User's UUID (for logging/context)
    
    Returns:
        Response text from Ria with personality
    
    Raises:
        Exception: If LLM call fails (caller should handle gracefully)
    """
    logger.info(f"Handling general chat for user {user_uuid}: {user_message[:100]}")
    
    headers = {
        "Content-Type": "application/json",
        "api-key": API_KEY
    }
    
    payload = {
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_message}
        ],
        "temperature": 1,
        "max_tokens": 250
    }
    
    try:
        logger.info("Calling LLM API for general chat")
        async with httpx.AsyncClient() as client:
            response = await client.post(
                GPT_URL, headers=headers, json=payload, timeout=30.0
            )
            
            if response.status_code != 200:
                logger.error(f"LLM API returned error status: {response.status_code} - {response.text[:200]}")
                raise Exception(f"LLM API error: {response.status_code}")
            
            data = response.json()
            llm_output = data["choices"][0]["message"]["content"].strip()
            logger.info(f"LLM response received: {llm_output[:200]}")
            
            return llm_output
            
    except httpx.RequestError as e:
        logger.error(f"Request error calling LLM API: {str(e)}", exc_info=True)
        raise Exception(f"Failed to reach AI service: {str(e)}")
