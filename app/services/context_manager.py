"""Context Manager for AI Query Agent

Inspired by LangChain's memory and context management patterns.
Maintains conversation history, error tracking, and provides structured prompts.
"""
import json
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class QueryAttempt:
    """Record of a single query attempt"""
    attempt_number: int
    sql: str
    success: bool
    error: Optional[str] = None
    results: Optional[List[Dict[str, Any]]] = None
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())


@dataclass
class ConversationContext:
    """Maintains full context of the query conversation"""
    user_question: str
    schema: Dict[str, List[str]]
    attempts: List[QueryAttempt] = field(default_factory=list)
    additional_queries: List[QueryAttempt] = field(default_factory=list)

    def add_attempt(self, sql: str, success: bool, error: Optional[str] = None,
                   results: Optional[List[Dict[str, Any]]] = None) -> None:
        """Record a query attempt"""
        attempt = QueryAttempt(
            attempt_number=len(self.attempts) + 1,
            sql=sql,
            success=success,
            error=error,
            results=results
        )
        self.attempts.append(attempt)

    def add_additional_query(self, sql: str, success: bool, error: Optional[str] = None,
                            results: Optional[List[Dict[str, Any]]] = None) -> None:
        """Record an additional info query"""
        query = QueryAttempt(
            attempt_number=len(self.additional_queries) + 1,
            sql=sql,
            success=success,
            error=error,
            results=results
        )
        self.additional_queries.append(query)

    def get_last_attempt(self) -> Optional[QueryAttempt]:
        """Get the most recent attempt"""
        return self.attempts[-1] if self.attempts else None

    def get_error_summary(self) -> str:
        """Summarize all errors encountered"""
        errors = [a.error for a in self.attempts if a.error]
        if not errors:
            return "No errors yet."
        return "\n".join([f"- {e}" for e in errors])

    def get_schema_hint(self) -> str:
        """Generate schema hints based on past errors"""
        hints = []

        # Check for case sensitivity issues
        for attempt in self.attempts:
            if attempt.error and "doesn't exist" in attempt.error.lower():
                hints.append("⚠️  Table names are case-sensitive! Use lowercase: " +
                           ", ".join(f"`{t}`" for t in self.schema.keys()))
                break

        # Check for column errors
        for attempt in self.attempts:
            if attempt.error and ("unknown column" in attempt.error.lower() or
                                 "column" in attempt.error.lower()):
                hints.append("⚠️  Double-check column names against the schema!")
                break

        return "\n".join(hints) if hints else ""


class ContextManager:
    """Manages context and generates prompts for the AI agent"""

    def __init__(self, user_question: str, schema: Dict[str, List[str]]):
        self.context = ConversationContext(user_question=user_question, schema=schema)

    def format_schema_compact(self) -> str:
        """Format schema in a compressed format to save tokens.

        Uses abbreviated format: table:col1,col2,col3 instead of verbose formatting.
        """
        lines = []
        for table_name, columns in self.context.schema.items():
            # Compact format: tablename(col1,col2,col3)
            cols = ",".join(columns)
            lines.append(f"{table_name}({cols})")
        return " | ".join(lines)

    def format_schema_for_prompt(self, include_hint: bool = False) -> str:
        """Format schema in a clear but token-efficient way.

        Args:
            include_hint: Whether to include case sensitivity warning
        """
        lines = []
        if include_hint:
            lines.append("TABLES (case-sensitive, use lowercase):")

        for table_name, columns in self.context.schema.items():
            # More compact: table(col1,col2,col3) instead of multiple lines
            cols = ", ".join(columns[:10])  # Limit to first 10 columns to save tokens
            if len(columns) > 10:
                cols += f" ...+{len(columns)-10} more"
            lines.append(f"  {table_name}({cols})")

        return "\n".join(lines)

    def get_relevant_schema(self, sql: str) -> str:
        """Extract only the relevant schema for tables mentioned in the SQL.

        This dramatically reduces tokens by only including tables actually used.
        """
        sql_lower = sql.lower()
        relevant_tables = []

        for table_name in self.context.schema.keys():
            if table_name.lower() in sql_lower:
                relevant_tables.append(table_name)

        if not relevant_tables:
            # No matches found, return compact full schema
            return self.format_schema_compact()

        # Return only relevant tables in compact format
        lines = []
        for table in relevant_tables:
            cols = ",".join(self.context.schema[table])
            lines.append(f"{table}({cols})")
        return " | ".join(lines)

    def build_initial_sql_prompt(self) -> List[Dict[str, str]]:
        """Generate initial SQL prompt as message list"""
        schema_compact = self.format_schema_compact()
        table_names = ", ".join(f"`{t}`" for t in self.context.schema.keys())

        system_msg = f"""# ROLE: MySQL Query Generator

## OBJECTIVE
Generate safe, read-only SELECT queries for MySQL database.

## DATABASE SCHEMA
{schema_compact}

## GENERATION PROTOCOL
1. PARSE user request for data requirements
2. MAP requirements to schema tables/columns
3. VALIDATE table names (MUST be lowercase, case-sensitive)
4. CONSTRUCT query with proper MySQL syntax
5. RETURN only SQL query (no explanations, markdown, or JSON)

## CONSTRAINTS
- TABLES: {table_names}
- OPERATIONS: SELECT only (no INSERT/UPDATE/DELETE/DROP/ALTER/CREATE)
- SYNTAX: MySQL-compliant
- TABLE_NAMES: lowercase, case-sensitive
- OUTPUT: Raw SQL query only

## QUERY REQUIREMENTS
✓ Must start with SELECT
✓ Use backticks for identifiers if needed
✓ Proper JOIN syntax if multiple tables
✓ Valid WHERE clauses if filtering
✓ Explicit column names (avoid SELECT *)

## OUTPUT FORMAT
[SQL QUERY ONLY - NO OTHER TEXT]"""

        user_msg = f"""User Request: {self.context.user_question}

Generate MySQL SELECT query."""

        return [
            {"role": "system", "content": system_msg},
            {"role": "user", "content": user_msg}
        ]

    def build_retry_prompt(self) -> List[Dict[str, str]]:
        """Generate retry prompt with context"""
        last_attempt = self.context.get_last_attempt()
        schema_hints = self.context.get_schema_hint()
        relevant_schema = self.get_relevant_schema(last_attempt.sql if last_attempt else "")
        table_names = ", ".join(f"`{t}`" for t in self.context.schema.keys())

        system_msg = f"""# ROLE: MySQL Query Generator (Error Recovery Mode)

## OBJECTIVE
Fix failed SQL query based on error analysis.

## DATABASE SCHEMA (Relevant Tables)
{relevant_schema}

## ERROR RECOVERY PROTOCOL
1. ANALYZE previous error message
2. IDENTIFY root cause (table name? column? syntax?)
3. APPLY corrections:
   - Table names → lowercase: {table_names}
   - Column names → verify against schema
   - Syntax → MySQL-compliant
4. GENERATE corrected query
5. RETURN only SQL (no explanations)

## PREVIOUS ATTEMPTS"""

        error_context = ""
        for attempt in self.context.attempts[-2:]:
            error_context += f"\n\n### Attempt {attempt.attempt_number}\nSQL: {attempt.sql}"
            if attempt.error:
                error_context += f"\nERROR: {attempt.error}"

        if schema_hints:
            error_context += f"\n\n### Schema Hints\n{schema_hints}"

        system_msg += error_context

        system_msg += f"""

## CONSTRAINTS
- TABLES: {table_names} (LOWERCASE)
- OUTPUT: SQL query only (no text, markdown, JSON)
- MUST: Start with SELECT
- FIX: Address the error shown above"""

        user_msg = f"""User Request: {self.context.user_question}

Generate CORRECTED MySQL SELECT query."""

        return [
            {"role": "system", "content": system_msg},
            {"role": "user", "content": user_msg}
        ]

    def build_summary_prompt(self, sql: str, results: List[Dict[str, Any]]) -> str:
        """Generate prompt for summarizing results"""
        # Truncate results to avoid token overflow
        results_preview = results[:20]  # Reduced from 50 to 20
        results_json = json.dumps(results_preview, indent=None)  # No indent to save tokens

        result_info = f"{len(results)} rows" if len(results) <= 20 else f"{len(results)} rows (showing first 20)"

        return f"""Answer the user's question based on query results.

QUESTION: {self.context.user_question}

SQL: {sql}

RESULTS ({result_info}):
{results_json}

If you need MORE data, respond:
MORE_INFO_NEEDED
[Your SELECT query - remember lowercase tables: {", ".join(list(self.context.schema.keys())[:5])}...]

Otherwise, provide a clear answer."""

    def build_additional_query_prompt(self,
                                     all_queries: List[tuple[str, List[Dict[str, Any]]]]) -> str:
        """Generate prompt for requesting additional information"""

        context_info = "PREVIOUS QUERIES:\n"

        for i, (sql, results) in enumerate(all_queries, 1):
            context_info += f"\n{i}. {sql}\n"
            # Only show first 10 rows and strip indent for compactness
            results_preview = results[:10]
            if len(results) <= 10:
                context_info += f"   Results: {json.dumps(results_preview, indent=None)}\n"
            else:
                context_info += f"   Results: {json.dumps(results_preview, indent=None)} ...({len(results)} total)\n"

        table_list = ", ".join(list(self.context.schema.keys())[:5])

        return f"""Answer based on ALL query results.

QUESTION: {self.context.user_question}

{context_info}

Need MORE data? Respond:
MORE_INFO_NEEDED
[SELECT query - lowercase tables: {table_list}...]

Otherwise, answer based on data above."""

    def record_attempt(self, sql: str, success: bool, error: Optional[str] = None,
                      results: Optional[List[Dict[str, Any]]] = None) -> None:
        """Record a query attempt"""
        self.context.add_attempt(sql, success, error, results)

    def record_additional_query(self, sql: str, success: bool, error: Optional[str] = None,
                               results: Optional[List[Dict[str, Any]]] = None) -> None:
        """Record an additional info query"""
        self.context.add_additional_query(sql, success, error, results)

    def get_context_summary(self) -> Dict[str, Any]:
        """Get a summary of the entire context for logging"""
        return {
            "user_question": self.context.user_question,
            "total_attempts": len(self.context.attempts),
            "successful_attempts": sum(1 for a in self.context.attempts if a.success),
            "total_additional_queries": len(self.context.additional_queries),
            "errors": self.context.get_error_summary()
        }
