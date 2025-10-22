"""LangChain-Enhanced Query Agent

Integrates LangChain components while maintaining backward compatibility.
Supports both LangChain agent mode and traditional mode.
"""
from typing import Optional
from app.services.langchain_llm import get_llm_service, check_llm_health
from app.services.langchain_memory import LangChainMemoryManager
from app.services.langchain_agent import run_sql_agent
from app.services.db import get_schema
from app.services.logger_service import log_debug, log_schema
from app.config import SETTINGS
import logging

logger = logging.getLogger(__name__)


async def ai_query_response_langchain(user_question: str, use_agent: bool = True) -> str:
    """LangChain-powered query response with agent or memory-based approach

    Args:
        user_question: Natural language question
        use_agent: If True, use LangChain agent; if False, use memory-based approach

    Returns:
        Answer or error message
    """
    schema = get_schema()

    if not schema:
        return _get_schema_diagnostic()

    log_schema(schema)
    log_debug("Starting LangChain query response", {
        "question": user_question,
        "mode": "agent" if use_agent else "memory"
    })

    # Health check
    is_healthy, health_message = await check_llm_health()
    if not is_healthy:
        return _get_health_error(health_message)

    try:
        llm_service = get_llm_service()

        if use_agent:
            # Use LangChain Agent with tools
            log_debug("Using LangChain agent mode")
            return await run_sql_agent(llm_service.llm, user_question, schema)
        else:
            # Use LangChain Memory with manual orchestration
            log_debug("Using LangChain memory mode")
            return await _memory_based_approach(user_question, schema, llm_service)

    except Exception as e:
        error_msg = f"LangChain query processing failed: {str(e)}"
        log_debug("LangChain error", {"error": error_msg})
        return error_msg


async def _memory_based_approach(user_question: str, schema: dict, llm_service) -> str:
    """Memory-based approach using LangChain memory components"""
    from app.services.db import execute_query, log_query
    from app.services.sql_service import extract_sql

    memory_manager = LangChainMemoryManager(user_question, schema)
    max_attempts = 3
    attempt = 0

    while attempt < max_attempts:
        log_debug("Memory-based attempt", {"attempt": attempt + 1})

        # Build prompt using memory
        if attempt == 0:
            messages = memory_manager.build_initial_sql_prompt()
        else:
            messages = memory_manager.build_retry_prompt()

        # Get LLM response
        response = await llm_service.chat(messages)
        if not response:
            memory_manager.record_attempt("", False, "No LLM response")
            attempt += 1
            continue

        # Extract and validate SQL
        try:
            cleaned_sql = extract_sql(response)
            if not cleaned_sql.lower().lstrip().startswith("select"):
                error = f"Non-SELECT query: {cleaned_sql[:100]}"
                memory_manager.record_attempt(cleaned_sql, False, error)
                attempt += 1
                continue

            # Execute query
            log_query(cleaned_sql)
            results = execute_query(cleaned_sql)
            memory_manager.record_attempt(cleaned_sql, True, None, results)

            # Get summary
            summary_messages = memory_manager.build_summary_prompt(cleaned_sql, results)
            summary = await llm_service.chat(summary_messages)

            if summary:
                log_debug("Memory-based success", memory_manager.get_context_summary())
                return summary.strip()
            else:
                attempt += 1

        except Exception as e:
            error = f"Query execution failed: {str(e)}"
            memory_manager.record_attempt(cleaned_sql if 'cleaned_sql' in locals() else "", False, error)
            attempt += 1

    return f"Failed to generate valid query after {max_attempts} attempts. Check logs for details."


def _get_schema_diagnostic() -> str:
    """Return schema diagnostic message"""
    return (
        "Database schema could not be loaded. Please verify database connectivity and credentials.\n"
        f"MYSQL_HOST={SETTINGS.mysql_host}  MYSQL_PORT={SETTINGS.mysql_port}  DB={SETTINGS.mysql_database}\n"
        "Checklist:\n"
        "  1. Is MySQL running and accessible from this host?\n"
        "  2. Are host/port/user/password correct in your .env file?\n"
        "  3. Does the user have SELECT privileges on the target schema?\n"
        "  4. Can you connect manually (e.g. mysql -h host -u user -p)?\n"
        "Since no tables are available, the system cannot answer data questions."
    )


def _get_health_error(health_message: str) -> str:
    """Return health check error message"""
    return (
        f"LLM is not responding to basic queries: {health_message}\n\nPlease verify:\n"
        f"1. LLM_API_URL is correct: {SETTINGS.llm_api_url}\n"
        f"2. LLM_MODEL exists: {SETTINGS.llm_model}\n"
        "3. API token is valid\n4. LLM service is running\n5. Try a faster / smaller model"
    )

