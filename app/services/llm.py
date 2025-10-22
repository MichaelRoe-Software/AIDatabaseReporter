"""LLM client utilities.

Provides:
- Unified health check with minimal token usage
- Chat completion wrapper (llm_chat)
- Persistent async HTTP client reuse
Configuration is sourced from app.config.SETTINGS.
"""

import httpx
import logging
from typing import List, Dict, Any, Optional, Tuple
from app.config import SETTINGS

logger = logging.getLogger(__name__)

LLM_API_URL = SETTINGS.llm_api_url
LLM_API_TOKEN = SETTINGS.llm_api_token
LLM_TIMEOUT = SETTINGS.llm_timeout
LLM_MODEL = SETTINGS.llm_model
LLM_TEMPERATURE = SETTINGS.llm_temperature

_client: Optional[httpx.AsyncClient] = None

def get_client() -> httpx.AsyncClient:
    """Return (and lazily create) a shared AsyncClient."""
    global _client
    if _client is None:
        _client = httpx.AsyncClient()
    return _client

async def check_llm_health() -> Tuple[bool, str]:
    """Check if LLM is reachable and responding minimally.

    Returns (is_healthy, message). A timeout during the quick probe is treated
    as soft-success to avoid blocking slower models, communicating the warning.
    """
    try:
        logger.info(f"Checking LLM health at {LLM_API_URL} with model {LLM_MODEL}")
        client = get_client()
        headers = {"Content-Type": "application/json"}
        if LLM_API_TOKEN:
            headers["Authorization"] = f"Bearer {LLM_API_TOKEN}"
        payload = {
            "model": LLM_MODEL,
            "messages": [{"role": "system", "content": "Hi"}],
            "temperature": 0.1,
            "max_tokens": 5
        }
        resp = await client.post(LLM_API_URL, headers=headers, json=payload, timeout=60.0)
        resp.raise_for_status()
        data = resp.json()
        if data.get('choices'):
            logger.info(f"✓ LLM health check passed - model {LLM_MODEL} responding")
            return True, "LLM is healthy and responding"
        return False, "LLM responded but 'choices' missing or empty"
    except httpx.TimeoutException:
        error = ("LLM health check timeout (60s). Model may still succeed with full timeout "
                f"({LLM_TIMEOUT}s). Proceeding with caution.")
        logger.error(error)
        return True, error
    except httpx.HTTPStatusError as e:
        msg = f"LLM HTTP error {e.response.status_code}: {e.response.text[:120]}"
        logger.error(msg)
        return False, msg
    except Exception as e:
        msg = f"LLM health check failed: {e}"
        logger.error(msg)
        return False, msg

async def llm_chat(messages: List[Dict[str, Any]], model: Optional[str] = None,
                   temperature: Optional[float] = None, timeout: Optional[int] = None) -> Optional[str]:
    """Send a chat completion request and return the assistant content or None on failure."""
    model = model or LLM_MODEL
    temperature = temperature if temperature is not None else LLM_TEMPERATURE
    request_timeout = timeout if timeout is not None else LLM_TIMEOUT

    headers = {"Content-Type": "application/json"}
    if LLM_API_TOKEN:
        headers["Authorization"] = f"Bearer {LLM_API_TOKEN}"
    payload = {"model": model, "messages": messages, "temperature": temperature}
    try:
        client = get_client()
        logger.info(f"Sending LLM request (model={model}, timeout={request_timeout}s)")
        resp = await client.post(LLM_API_URL, headers=headers, json=payload, timeout=request_timeout)
        resp.raise_for_status()
        data = resp.json()
        content = data.get('choices', [{}])[0].get('message', {}).get('content')
        logger.info(f"Received LLM response ({len(content or '')} chars)")
        return content
    except httpx.TimeoutException as e:
        logger.error(f"LLM request timeout after {request_timeout}s: {e}")
        return None
    except httpx.HTTPStatusError as e:
        logger.error(f"LLM HTTP error {e.response.status_code}: {e.response.text[:200]}")
        return None
    except Exception as e:
        logger.error(f"Error querying LLM: {e}")
        return None

async def cleanup_client() -> None:
    """Close the shared AsyncClient on application shutdown."""
    global _client
    if _client:
        await _client.aclose()
        _client = None
