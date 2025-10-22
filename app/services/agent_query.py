"""Agent: natural language question -> answer via read-only SQL.

Workflow:
 1. Load (cached) schema; if empty, return diagnostic.
 2. Lightweight LLM health probe.
 3. Ask LLM if schema alone answers question (structure-only check).
 4. Iteratively generate / execute SELECT SQL until success or attempts exhausted.
 5. Summarise results with a secondary prompt.
"""
import json
import logging
from typing import Any, Dict, List, Optional
from app.services.llm import llm_chat
from app.services.db import execute_query, get_schema, log_query
from app.services.logger_service import log_debug, log_schema
from app.services.sql_service import extract_sql
from app.services.llm_health_service import check_llm_health
from app.services.context_manager import ContextManager
from app.config import SETTINGS

logger = logging.getLogger(__name__)

# ------------------------- Prompt Builders ------------------------- #

def _schema_answer_prompt(question: str, schema: Dict[str, List[str]]) -> str:
    return f"""
This is a context prompt for a request about information, about or in the database
Reply with ONLY the word 'NEED_QUERY' and nothing else.
Request: "{question}"
Schema: {json.dumps(schema)}
"""

def _initial_sql_prompt(question: str, schema: Dict[str, List[str]]) -> str:
    return f"""
Using the knowledge given about the schema of the database, generate a safe, read-only SQL query for MySQL.
To gain more information to assist in answering the question: "{question}". 
Only return the SQL, nothing else.
"""

def _retry_sql_prompt(last_sql: str, last_results: Optional[List[Dict[str, Any]]], last_error: Optional[str], schema: Dict[str, Any]) -> str:
    return f"""
You are a MySQL query generator.

Previous query:
{last_sql}

Error:
{last_error}

IMPORTANT:
- Table names are case-sensitive and lowercase: {', '.join(schema.keys())}
- Only return a valid SELECT query for MySQL.
- Do NOT include explanations, JSON, or any other text.
- Your response must start with SELECT and contain only the SQL query.

Respond with ONLY the corrected SQL query.
Schema: {json.dumps(schema)}
"""

def _summary_prompt(question: str, sql: str, rows: List[Dict[str, Any]]) -> str:
    return f"""
Write a clear, human-readable answer to the user's question based on the results.
If more information is needed, return MORE_INFO_NEEDED. And then the SQL query.
Request: {question}
SQL: {sql}
Results: {json.dumps(rows)[:5000]}
"""

# --------------------------- Public API ---------------------------- #

async def ai_query_response(user_question: str, max_attempts: int = 3) -> str:
    """Return an answer to the user question or an explanatory error message.

    Parameters
    ----------
    user_question : str
        Natural language question.
    max_attempts : int, default 3
        Maximum SQL generation attempts.
    """
    schema = get_schema()

    if not schema:
        db_diag = (
            "Database schema could not be loaded. Please verify database connectivity and credentials.\n"
            f"MYSQL_HOST={SETTINGS.mysql_host}  MYSQL_PORT={SETTINGS.mysql_port}  DB={SETTINGS.mysql_database}\n"
            "Checklist:\n"
            "  1. Is MySQL running and accessible from this host?\n"
            "  2. Are host/port/user/password correct in your .env file?\n"
            "  3. Does the user have SELECT privileges on the target schema?\n"
            "  4. Can you connect manually (e.g. mysql -h host -u user -p)?\n"
            "  5. If using Docker, is the container network exposing the port?\n"
            "Since no tables are available, the system cannot answer data questions."
        )
        log_debug("Empty schema detected", {"diagnostic": db_diag})
        return db_diag

    log_schema(schema)
    log_debug("Starting ai_query_response", {"user_question": user_question, "max_attempts": max_attempts})

    # Health probe (soft-fail logic handled inside implementation)
    log_debug("Checking LLM health")
    is_healthy, health_message = await check_llm_health()
    log_debug("LLM health check result", {"is_healthy": is_healthy, "message": health_message})
    if not is_healthy:
        error_msg = (
            f"LLM is not responding to basic queries: {health_message}\n\nPlease verify:\n"
            f"1. LLM_API_URL is correct: {SETTINGS.llm_api_url}\n"
            f"2. LLM_MODEL exists: {SETTINGS.llm_model}\n"
            "3. API token is valid\n4. LLM service is running\n5. Try a faster / smaller model"
        )
        log_debug("Aborting due to failed health check", {"error": error_msg})
        return error_msg

    # Step 1: Provide as schema context
    schema_prompt = _schema_answer_prompt(user_question, schema)
    log_debug("Schema check prompt sent to LLM", {"prompt": schema_prompt})
    schema_response = await llm_chat([{"role": "system", "content": schema_prompt}])
    log_debug("Schema check response", {"response": schema_response})
    if schema_response and "NEED_QUERY" not in schema_response.upper():
        log_debug("Answer found in schema, returning directly")
        return schema_response.strip()

    log_debug("Query requested, proceeding to generate SQL")

    # Initialize Context Manager
    ctx_manager = ContextManager(user_question, schema)
    log_debug("Context manager initialized")

    # Step 2: Iterative SQL attempts
    attempt = 0
    last_sql: Optional[str] = None
    last_results: Optional[List[Dict[str, Any]]] = None
    last_error: Optional[str] = None

    while attempt < max_attempts:
        log_debug("SQL attempt iteration", {"attempt": attempt + 1, "max_attempts": max_attempts})

        # Use context manager to build prompts
        if attempt == 0:
            prompt = ctx_manager.build_initial_sql_prompt()
        else:
            prompt = ctx_manager.build_retry_prompt()

        log_debug("Prompt sent to LLM", {"prompt": prompt})
        response = await llm_chat([{"role": "user", "content": prompt}])
        log_debug("LLM Response", {"response": response})

        if not response:
            last_error = "LLM did not return a response"
            log_debug("Empty LLM response", {"attempt": attempt + 1})
            ctx_manager.record_attempt("", False, last_error)
            attempt += 1
            continue

        try:
            cleaned_sql = extract_sql(response)
            log_debug("Extracted SQL", {"cleaned_sql": cleaned_sql})
            if not cleaned_sql.lower().lstrip().startswith("select"):
                last_error = f"AI generated non-read-only / invalid query: {cleaned_sql}"
                log_debug("Validation failed (non-select)", {"error": last_error})
                last_sql = cleaned_sql
                ctx_manager.record_attempt(cleaned_sql, False, last_error)
                attempt += 1
                continue

            log_query(cleaned_sql)
            results = execute_query(cleaned_sql)
            log_debug("Query executed", {"row_count": len(results)})
            last_sql = cleaned_sql
            last_results = results
            last_error = None

            # Record successful query execution
            ctx_manager.record_attempt(cleaned_sql, True, None, results)

            # Inner loop: Allow AI to request more information
            all_query_results = [(cleaned_sql, results)]
            max_info_queries = 5  # Prevent infinite loops
            info_query_count = 0
            should_retry_from_scratch = False  # Track if we need to retry the outer loop

            while info_query_count < max_info_queries:
                # Use context manager to build summary prompt with full context
                if info_query_count == 0:
                    summary_prompt = ctx_manager.build_summary_prompt(cleaned_sql, results)
                else:
                    summary_prompt = ctx_manager.build_additional_query_prompt(all_query_results)

                log_debug("Summary prompt sent to LLM", {"prompt": summary_prompt, "info_query_count": info_query_count})
                summary = await llm_chat([{"role": "user", "content": summary_prompt}])
                log_debug("Summary response", {"summary": summary, "summary_len": len(summary or '')})

                if not summary:
                    last_error = "AI did not return a summary"
                    log_debug("Empty summary response")
                    should_retry_from_scratch = True
                    break

                # Check if AI needs more info
                if "MORE_INFO_NEEDED" in summary.upper():
                    log_debug("AI requested more information", {"info_query_count": info_query_count + 1})
                    # Extract SQL from the response
                    additional_sql = extract_sql(summary.split("MORE_INFO_NEEDED", 1)[1] if "MORE_INFO_NEEDED" in summary else summary)

                    if not additional_sql or not additional_sql.lower().lstrip().startswith("select"):
                        last_error = f"AI requested more info but provided invalid SQL: {additional_sql}"
                        log_debug("Invalid additional SQL", {"error": last_error})
                        should_retry_from_scratch = True
                        break

                    try:
                        log_query(additional_sql)
                        additional_results = execute_query(additional_sql)
                        log_debug("Additional query executed", {"row_count": len(additional_results)})
                        all_query_results.append((additional_sql, additional_results))
                        ctx_manager.record_additional_query(additional_sql, True, None, additional_results)
                        info_query_count += 1
                    except Exception as e:
                        last_error = f"Additional query failed: {str(e)}"
                        log_debug("Additional query execution failed", {"error": last_error})
                        ctx_manager.record_additional_query(additional_sql, False, str(e))
                        should_retry_from_scratch = True
                        break
                else:
                    # AI provided final answer - SUCCESS!
                    log_debug("AI provided final answer")
                    log_debug("Final context summary", ctx_manager.get_context_summary())
                    return summary.strip()

            # If we exited the loop without a final answer
            if info_query_count >= max_info_queries:
                last_error = f"AI requested too many additional queries ({max_info_queries})"
                log_debug("Max info queries exceeded", {"error": last_error})
                should_retry_from_scratch = True

            # Only increment attempt if we need to retry from scratch
            if should_retry_from_scratch:
                log_debug("Inner loop failed, incrementing attempt counter", {"attempt": attempt + 1})
                attempt += 1
            else:
                # If we got here without should_retry_from_scratch being set and without returning,
                # something unexpected happened - treat it as a failure
                log_debug("Unexpected exit from inner loop without success or error flag", {"attempt": attempt + 1})
                last_error = "Unexpected failure in summary generation loop"
                attempt += 1

        except Exception as e:
            last_error = f"Query execution failed: {str(e)}"
            log_debug("Query execution error", {"error": last_error, "attempt": attempt + 1})
            last_sql = cleaned_sql if 'cleaned_sql' in locals() else None
            ctx_manager.record_attempt(last_sql or "", False, last_error)
            attempt += 1

    # Exhausted attempts
    log_debug("All attempts exhausted", ctx_manager.get_context_summary())
    error_msg = (
        f"Failed to generate a valid query after {max_attempts} attempts.\n"
        f"Last Error: {last_error}\nLast SQL: {last_sql}\n"
        "Check logs/debug.log for full trace if DEBUG_MODE is enabled."
    )
    log_debug("All attempts failed", {"error": error_msg})
    return error_msg
