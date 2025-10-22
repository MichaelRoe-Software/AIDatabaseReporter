"""LangChain-based LLM Service

Replaces custom HTTP client with LangChain's ChatOpenAI for better:
- Context management
- Token tracking
- Error handling
- Callback support
"""
from typing import Optional, List, Dict, Any
from langchain_core.messages import HumanMessage, SystemMessage, AIMessage
from langchain_openai import ChatOpenAI
from langchain_core.callbacks import CallbackManagerForLLMRun
from app.config import SETTINGS
import logging

logger = logging.getLogger(__name__)


class LangChainLLMService:
    """LangChain-based LLM service with enhanced capabilities"""

    def __init__(self):
        """Initialize LangChain ChatOpenAI with settings"""
        # LangChain automatically appends /chat/completions to the base_url
        # So we need to remove it if it's already in the configured URL
        base_url = SETTINGS.llm_api_url
        if base_url.endswith("/chat/completions"):
            base_url = base_url[:-len("/chat/completions")]

        self.llm = ChatOpenAI(
            model=SETTINGS.llm_model,
            temperature=SETTINGS.llm_temperature,
            timeout=SETTINGS.llm_timeout,
            base_url=base_url,
            api_key=SETTINGS.llm_api_token or "dummy",
            max_retries=2,
        )
        logger.info(f"LangChain LLM initialized: {SETTINGS.llm_model} at {base_url}")

    def convert_messages(self, messages: List[Dict[str, str]]) -> List:
        """Convert dict messages to LangChain message objects"""
        langchain_messages = []
        for msg in messages:
            role = msg.get("role", "user")
            content = msg.get("content", "")

            if role == "system":
                langchain_messages.append(SystemMessage(content=content))
            elif role == "assistant":
                langchain_messages.append(AIMessage(content=content))
            else:  # user or default
                langchain_messages.append(HumanMessage(content=content))

        return langchain_messages

    async def chat(self, messages: List[Dict[str, str]]) -> Optional[str]:
        """Send chat completion request using LangChain

        Args:
            messages: List of message dicts with 'role' and 'content'

        Returns:
            Response content or None on failure
        """
        try:
            langchain_messages = self.convert_messages(messages)
            logger.info(f"Sending {len(langchain_messages)} messages to LLM")

            response = await self.llm.ainvoke(langchain_messages)
            content = response.content

            logger.info(f"Received response ({len(content)} chars)")
            return content

        except Exception as e:
            logger.error(f"LLM request failed: {e}")
            return None

    async def health_check(self) -> tuple[bool, str]:
        """Quick health check using LangChain

        Returns:
            (is_healthy, message)
        """
        try:
            logger.info(f"Health check for {SETTINGS.llm_model}")
            messages = [HumanMessage(content="Hi")]

            # Use shorter timeout for health check
            response = await self.llm.ainvoke(messages, config={"timeout": 60})

            if response and response.content:
                logger.info(f"✓ LLM health check passed")
                return True, "LLM is healthy and responding"
            return False, "LLM responded but content is empty"

        except Exception as e:
            msg = f"LLM health check failed: {str(e)}"
            logger.error(msg)
            return False, msg


# Global instance
_llm_service: Optional[LangChainLLMService] = None


def get_llm_service() -> LangChainLLMService:
    """Get or create global LLM service instance"""
    global _llm_service
    if _llm_service is None:
        _llm_service = LangChainLLMService()
    return _llm_service


async def llm_chat(messages: List[Dict[str, str]]) -> Optional[str]:
    """Compatibility wrapper for existing code"""
    service = get_llm_service()
    return await service.chat(messages)


async def check_llm_health() -> tuple[bool, str]:
    """Compatibility wrapper for health checks"""
    service = get_llm_service()
    return await service.health_check()
