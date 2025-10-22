"""LangChain Memory Integration for Query Agent

Uses LangChain's memory components to maintain conversation history,
query attempts, and schema context with better token management.
"""
from typing import List, Dict, Any, Optional
from langchain.memory import ConversationBufferMemory
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage
from dataclasses import dataclass, field
from datetime import datetime
import json


@dataclass
class QueryAttempt:
    """Record of a single query attempt"""
    attempt_number: int
    sql: str
    success: bool
    error: Optional[str] = None
    results: Optional[List[Dict[str, Any]]] = None
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())


class LangChainMemoryManager:
    """Enhanced memory manager using LangChain components"""

    def __init__(self, user_question: str, schema: Dict[str, List[str]]):
        self.user_question = user_question
        self.schema = schema
        self.attempts: List[QueryAttempt] = []
        self.additional_queries: List[QueryAttempt] = []

        # LangChain conversation memory for chat history
        self.conversation_memory = ConversationBufferMemory(
            memory_key="chat_history",
            return_messages=True,
            input_key="input",
            output_key="output"
        )

        # Store schema context in memory variables
        self.conversation_memory.save_context(
            {"input": "System initialized"},
            {"output": f"Ready to help with: {user_question}"}
        )

    def format_schema_compact(self) -> str:
        """Compact schema format: table(col1,col2,col3)"""
        lines = []
        for table_name, columns in self.schema.items():
            cols = ",".join(columns)
            lines.append(f"{table_name}({cols})")
        return " | ".join(lines)

    def get_relevant_schema(self, sql: str) -> str:
        """Extract only relevant schema for tables in SQL"""
        sql_lower = sql.lower()
        relevant_tables = [t for t in self.schema.keys() if t.lower() in sql_lower]

        if not relevant_tables:
            return self.format_schema_compact()

        lines = [f"{t}({','.join(self.schema[t])})" for t in relevant_tables]
        return " | ".join(lines)

    def record_attempt(self, sql: str, success: bool, error: Optional[str] = None,
                      results: Optional[List[Dict[str, Any]]] = None) -> None:
        """Record a query attempt in memory"""
        attempt = QueryAttempt(
            attempt_number=len(self.attempts) + 1,
            sql=sql,
            success=success,
            error=error,
            results=results
        )
        self.attempts.append(attempt)

        # Store in LangChain memory
        status = "succeeded" if success else f"failed: {error}"
        self.conversation_memory.save_context(
            {"input": f"Generated SQL: {sql}"},
            {"output": f"Query {status}"}
        )

    def record_additional_query(self, sql: str, success: bool, error: Optional[str] = None,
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
        """Get most recent attempt"""
        return self.attempts[-1] if self.attempts else None

    def get_schema_hint(self) -> str:
        """Generate hints based on errors"""
        hints = []

        for attempt in self.attempts:
            if attempt.error and "doesn't exist" in attempt.error.lower():
                hints.append("⚠️  Table names are case-sensitive! Use lowercase: " +
                           ", ".join(f"`{t}`" for t in self.schema.keys()))
                break

        for attempt in self.attempts:
            if attempt.error and ("unknown column" in attempt.error.lower() or
                                 "column" in attempt.error.lower()):
                hints.append("⚠️  Double-check column names against the schema!")
                break

        return "\n".join(hints) if hints else ""

    def build_initial_sql_prompt(self) -> List[Dict[str, str]]:
        """Generate initial SQL prompt as message list"""
        schema_compact = self.format_schema_compact()
        table_names = ", ".join(f"`{t}`" for t in self.schema.keys())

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

        user_msg = f"""User Request: {self.user_question}

Generate MySQL SELECT query."""

        return [
            {"role": "system", "content": system_msg},
            {"role": "user", "content": user_msg}
        ]

    def build_retry_prompt(self) -> List[Dict[str, str]]:
        """Generate retry prompt with context"""
        last_attempt = self.get_last_attempt()
        schema_hints = self.get_schema_hint()
        relevant_schema = self.get_relevant_schema(last_attempt.sql if last_attempt else "")
        table_names = ", ".join(f"`{t}`" for t in self.schema.keys())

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
        for attempt in self.attempts[-2:]:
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

        user_msg = f"""User Request: {self.user_question}

Generate CORRECTED MySQL SELECT query."""

        return [
            {"role": "system", "content": system_msg},
            {"role": "user", "content": user_msg}
        ]

    def build_summary_prompt(self, sql: str, results: List[Dict[str, Any]]) -> List[Dict[str, str]]:
        """Generate summary prompt"""
        results_preview = results[:20]
        results_json = json.dumps(results_preview, indent=None)
        result_info = f"{len(results)} rows" if len(results) <= 20 else f"{len(results)} rows (showing first 20)"

        system_msg = f"""# ROLE: Database Query Response Generator

## OBJECTIVE
Provide natural language answers based on SQL query results.

## RESPONSE PROTOCOL
1. ANALYZE query results
2. EXTRACT key information
3. IF insufficient data: Request MORE_INFO_NEEDED with specific SELECT query
4. ELSE: Generate clear, concise natural language answer

## MORE_INFO_NEEDED FORMAT
```
MORE_INFO_NEEDED
[SELECT query with lowercase table names]
```

## ANSWER FORMAT
Natural language response addressing the user's question directly."""

        user_msg = f"""User Question: {self.user_question}

Executed SQL: {sql}

Query Results ({result_info}):
{results_json}

Provide answer or request more data if needed."""

        return [
            {"role": "system", "content": system_msg},
            {"role": "user", "content": user_msg}
        ]

    def build_additional_query_prompt(self, all_queries: List[tuple[str, List[Dict[str, Any]]]]) -> List[Dict[str, str]]:
        """Generate prompt for additional queries"""
        context_info = "## PREVIOUS QUERIES\n"

        for i, (sql, results) in enumerate(all_queries, 1):
            context_info += f"\n### Query {i}\nSQL: {sql}\n"
            results_preview = results[:10]
            if len(results) <= 10:
                context_info += f"Results: {json.dumps(results_preview, indent=None)}\n"
            else:
                context_info += f"Results: {json.dumps(results_preview, indent=None)} ...({len(results)} total)\n"

        table_list = ", ".join(list(self.schema.keys())[:5])

        system_msg = f"""# ROLE: Database Query Response Generator (Multi-Query Context)

## OBJECTIVE
Synthesize answer from multiple query results or request additional data.

## AVAILABLE TABLES
{table_list}...

## RESPONSE PROTOCOL
1. ANALYZE all previous query results
2. SYNTHESIZE information
3. IF complete: Generate comprehensive answer
4. IF incomplete: Request MORE_INFO_NEEDED with SELECT query

## MORE_INFO_NEEDED FORMAT
```
MORE_INFO_NEEDED
[SELECT query - lowercase tables: {table_list}]
```"""

        user_msg = f"""User Question: {self.user_question}

{context_info}

Provide final answer or request additional data."""

        return [
            {"role": "system", "content": system_msg},
            {"role": "user", "content": user_msg}
        ]

    def get_context_summary(self) -> Dict[str, Any]:
        """Get summary for logging"""
        return {
            "user_question": self.user_question,
            "total_attempts": len(self.attempts),
            "successful_attempts": sum(1 for a in self.attempts if a.success),
            "total_additional_queries": len(self.additional_queries),
            "memory_messages": len(self.conversation_memory.chat_memory.messages)
        }
