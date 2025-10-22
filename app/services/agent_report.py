"""Agent: natural language question -> persisted report (text + optional CSV).

Shares iterative SQL generation flow with query agent but persists output
and returns identifiers for downstream retrieval.
"""

import json
import logging
import os
from typing import Any, Dict, List, Optional, Tuple
from app.services.llm import llm_chat
from app.services.db import execute_query, get_schema, save_report, log_query
from app.services.logger_service import log_debug, log_schema
from app.services.csv_service import save_csv
from app.services.sql_service import extract_sql
from app.services.llm_health_service import check_llm_health
from app.config import SETTINGS

logger = logging.getLogger(__name__)

# Prompt helpers

def _initial_sql_prompt(question: str, schema: Dict[str, List[str]]) -> str:
    return f"""
You are a SQL assistant. The full database schema is provided below; do not query for schema info, use this directly.
Given the question: "{question}", generate a safe, read-only SQL query for MySQL.
Only return the SQL, nothing else.
Schema: {json.dumps(schema)}
"""

def _retry_sql_prompt(last_sql: str, last_results: Optional[List[Dict[str, Any]]], last_error: Optional[str]) -> str:
    return f"""
Your previous query was: {last_sql}
Results: {json.dumps(last_results) if last_results else "None"}
Error: {last_error}
Did this query succeed? If not, suggest a new SQL query or approach. 
Respond with a JSON object: {{ "success": true/false, "sql": "..." }}
"""

def _summary_prompt(question: str, sql: str, rows: List[Dict[str, Any]]) -> str:
    return f"""
Question: {question}
SQL: {sql}
Results: {json.dumps(rows)[:5000]}

Write a clear, human-readable report summarizing the answer.
"""

async def agent_loop_csv(user_question: str, max_attempts: int = 3) -> Tuple[str, Optional[str]]:
    """Generate a report (text + optional CSV) answering the user's question.

    Returns
    -------
    (report_id, csv_path|None)
    """
    schema = get_schema()
    if not schema:
        db_diag = (
            "Database schema could not be loaded. Report generation aborted.\n"
            f"MYSQL_HOST={SETTINGS.mysql_host}  MYSQL_PORT={SETTINGS.mysql_port}  DB={SETTINGS.mysql_database}\n"
            "Troubleshooting: ensure MySQL is reachable & credentials have SELECT rights."
        )
        log_debug("Empty schema detected (report path)", {"diagnostic": db_diag})
        report_id = save_report(db_diag)
        return (report_id, None)

    log_schema(schema)
    log_debug("Starting agent_loop_csv", {"user_question": user_question, "max_attempts": max_attempts})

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
        report_id = save_report(error_msg)
        return (report_id, None)

    attempt = 0
    last_sql: Optional[str] = None
    last_results: Optional[List[Dict[str, Any]]] = None
    last_error: Optional[str] = None

    while attempt < max_attempts:
        log_debug("SQL attempt iteration", {"attempt": attempt + 1, "max_attempts": max_attempts})
        prompt = _initial_sql_prompt(user_question, schema) if attempt == 0 else _retry_sql_prompt(last_sql or "", last_results, last_error)
        log_debug("Prompt sent to LLM", {"prompt": prompt})
        response = await llm_chat([{"role": "system", "content": prompt}])
        log_debug("LLM Response", {"response": response})

        if not response:
            last_error = "LLM did not return a response"
            log_debug("Empty LLM response", {"attempt": attempt + 1})
            attempt += 1
            continue

        try:
            cleaned_sql = extract_sql(response)
            log_debug("Extracted SQL", {"cleaned_sql": cleaned_sql})
            if not cleaned_sql.lower().lstrip().startswith("select"):
                last_error = f"AI generated a non-read-only or invalid query: {cleaned_sql}"
                log_debug("Validation Failed", {"error": last_error})
                last_sql = cleaned_sql
                attempt += 1
                continue

            log_query(cleaned_sql)
            results = execute_query(cleaned_sql)
            log_debug("Query executed", {"row_count": len(results)})
            last_sql = cleaned_sql
            last_results = results
            last_error = None

            if results:
                summary_prompt = _summary_prompt(user_question, cleaned_sql, results)
                log_debug("Summary prompt sent to LLM", {"prompt": summary_prompt})
                report_text = await llm_chat([{"role": "system", "content": summary_prompt}])
                log_debug("Summary response", {"summary_len": len(report_text or '')})
                report_id = save_report(report_text or "AI did not return a summary.")
                csv_path = save_csv(results, base_name=report_id)
                log_debug("Report saved", {"report_id": report_id, "csv_path": csv_path})
                return (report_id, csv_path)
            else:
                last_error = "Query returned 0 rows."
                log_debug("Zero rows returned", {"sql": cleaned_sql})
                attempt += 1
        except Exception as e:
            logger.error("Error during SQL attempt", exc_info=True)
            last_error = str(e)
            log_debug("Exception in attempt", {"error": last_error, "type": type(e).__name__})
            attempt += 1

    error_msg = f"Failed to generate a valid query after {max_attempts} attempts.\nLast Error: {last_error}\nLast SQL: {last_sql}"
    log_debug("All attempts failed", {"error": error_msg})
    report_id = save_report(error_msg)
    return (report_id, None)
