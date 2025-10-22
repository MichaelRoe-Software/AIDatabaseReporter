"""Unified LLM health check facade.

Wraps the underlying llm.check_llm_health so agents and other components
stay decoupled from implementation details.
"""
from app.services.llm import check_llm_health as _base_check_llm_health

async def check_llm_health():
    """Unified LLM health check used by agent services.

    Delegates to app.services.llm.check_llm_health so CLI / API paths
    behave consistently. Returns (is_healthy: bool, message: str).
    """
    # Delegate directly; kept for future policy injection (e.g., circuit breaker)
    return await _base_check_llm_health()
