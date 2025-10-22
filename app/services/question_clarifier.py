"""Question Clarification Service

Pre-processes user questions through AI to:
1. Identify ambiguities and missing information
2. Ask clarifying questions if needed
3. Structure the request for optimal data retrieval
4. Maintain conversation context
"""
from typing import Optional, Dict, Any, List, Tuple
from dataclasses import dataclass, field
from datetime import datetime
import json
import logging
from app.services.logger_service import log_debug
from app.config import SETTINGS

logger = logging.getLogger(__name__)


@dataclass
class ClarificationContext:
    """Maintains context for a clarification conversation"""
    original_question: str
    conversation_history: List[Dict[str, str]] = field(default_factory=list)
    collected_info: Dict[str, Any] = field(default_factory=dict)
    is_clarified: bool = False
    final_structured_query: Optional[str] = None
    schema_context: Optional[Dict[str, List[str]]] = None

    def add_exchange(self, user_msg: str, ai_msg: str):
        """Add a conversation exchange"""
        self.conversation_history.append({
            "user": user_msg,
            "assistant": ai_msg,
            "timestamp": datetime.now().isoformat()
        })


class QuestionClarifier:
    """Handles question clarification through AI conversation"""

    def __init__(self, llm_service, schema: Dict[str, List[str]]):
        self.llm = llm_service
        self.schema = schema
        self.context: Optional[ClarificationContext] = None

    def _build_clarification_prompt(self, question: str, history: List[Dict[str, str]] = None) -> List[Dict[str, str]]:
        """Build prompt for clarification analysis"""
        # Create compact schema representation
        schema_info = " | ".join([
            f"{table}({','.join(cols[:5])}{'...' if len(cols) > 5 else ''})"
            for table, cols in self.schema.items()
        ])

        # Create detailed schema for system context
        detailed_schema = "\n".join([
            f"TABLE: {table}\nCOLUMNS: {', '.join(cols)}"
            for table, cols in self.schema.items()
        ])

        system_msg = f"""# ROLE: Database Query Clarification Assistant

## OBJECTIVE
Analyze user questions against database schema to identify ambiguities and generate structured query descriptions.

## DATABASE SCHEMA
```
{detailed_schema}
```

## ANALYSIS PROTOCOL
EXECUTE IN ORDER:
1. PARSE user question for keywords
2. MAP keywords to schema tables/columns
3. IDENTIFY missing parameters:
   - target_tables: []
   - target_columns: []
   - filter_criteria: null/specified
   - result_format: count/list/grouped/sorted
4. EVALUATE clarity: ALL parameters identified = CLEAR, ANY missing = UNCLEAR

## RESPONSE PROTOCOL
IF CLEAR:
  FORMAT: "CLEAR: {{structured_description}}"
  REQUIREMENTS:
    - Reference actual table names from schema
    - Reference actual column names from schema
    - Specify join conditions if multiple tables
    - Define filter criteria with operators
    - Define result presentation format
  
IF UNCLEAR:
  FORMAT: "{{clarifying_question}}"
  REQUIREMENTS:
    - Ask ONE specific question
    - Provide 2-3 concrete options based on schema
    - Reference available tables/columns
    - Be conversational and helpful

## EXAMPLES

### EXAMPLE 1: AMBIGUOUS
INPUT: "what stocks are at what sites"
ANALYSIS:
  - keywords: ["stocks", "sites"]
  - matched_tables: ["stocks", "sites"]
  - target_columns: MISSING
  - filter_criteria: null
  - result_format: MISSING
  - status: UNCLEAR
OUTPUT: "I found 'stocks' and 'sites' tables. Which information do you need?\n1. All stock items with site names (stocks.name, sites.location)\n2. Stock quantities per site (stocks.quantity grouped by sites.id)\n3. Complete stock and site details\nPlease specify."

### EXAMPLE 2: CLEAR
INPUT: "show all stock item names with their quantities and site locations"
ANALYSIS:
  - keywords: ["stock", "names", "quantities", "site", "locations"]
  - matched_tables: ["stocks", "sites"]
  - target_columns: ["stocks.name", "stocks.quantity", "sites.location"]
  - filter_criteria: null (all records)
  - result_format: list
  - status: CLEAR
OUTPUT: "CLEAR: SELECT stocks.name, stocks.quantity, sites.location FROM stocks JOIN sites ON stocks.site_id = sites.id. Return all records as list showing stock item name, quantity, and site location."

### EXAMPLE 3: NEEDS FILTER CLARIFICATION
INPUT: "how many users"
ANALYSIS:
  - keywords: ["count", "users"]
  - matched_tables: ["users"]
  - target_columns: ["COUNT(*)"]
  - filter_criteria: MISSING (time range?)
  - result_format: count
  - status: UNCLEAR
OUTPUT: "I can count users from the 'users' table. What time period?\n1. All time (all records)\n2. This month (October 2025)\n3. Last 30 days\n4. Custom date range\nPlease specify."

## CONSTRAINTS
- ONLY use tables/columns that exist in schema
- DO NOT assume table/column names not in schema
- ALWAYS validate against provided schema
- When CLEAR, output must be SQL-translatable description
- Current date: October 16, 2025"""

        messages = [{"role": "system", "content": system_msg}]

        if history:
            for exchange in history:
                messages.append({"role": "user", "content": exchange["user"]})
                messages.append({"role": "assistant", "content": exchange["assistant"]})
        # Add current question as user message
        if history:
            # Continuation with context
            messages.append({"role": "user",
                             "content": f"User provided more information: {question}\n\nRe-analyze with this additional context. Is the request now CLEAR?"})
        else:
            # Initial question
            messages.append({"role": "user",
                             "content": f"User Question: {question}\n\nAnalyze this question. Is it CLEAR or does it need clarification?"})

        return messages

    async def start_clarification(self, question: str) -> Tuple[bool, str]:
        """Start the clarification process

        Returns:
            (is_clear, message) - If clear, message is structured query; if not, it's a clarifying question
        """
        self.context = ClarificationContext(
            original_question=question,
            schema_context=self.schema
        )

        logger.info(f"Starting clarification for: {question}")
        log_debug("QuestionClarifier: Starting clarification", {
            "question": question,
            "schema_tables": list(self.schema.keys())
        })

        # Get initial clarification assessment
        messages = self._build_clarification_prompt(question)

        log_debug("QuestionClarifier: Prompt sent to LLM", {
            "question": question,
            "messages": messages,
            "message_count": len(messages)
        })

        response = await self.llm.chat(messages)

        log_debug("QuestionClarifier: LLM Response received", {
            "question": question,
            "response": response,
            "response_length": len(response) if response else 0
        })

        if not response:
            log_debug("QuestionClarifier: Empty response, treating as clear", {
                "fallback_to": question
            })
            return True, question  # Fallback: treat as clear

        # Check if AI says it's clear
        if response.strip().upper().startswith("CLEAR:"):
            structured_query = response[6:].strip()
            self.context.is_clarified = True
            self.context.final_structured_query = structured_query
            logger.info(f"Question is clear: {structured_query}")
            log_debug("QuestionClarifier: Question marked as CLEAR", {
                "original_question": question,
                "structured_query": structured_query
            })
            return True, structured_query

        # Question needs clarification
        self.context.add_exchange(question, response)
        logger.info(f"Clarification needed: {response}")
        log_debug("QuestionClarifier: Clarification needed", {
            "original_question": question,
            "clarifying_question": response
        })
        return False, response

    async def continue_clarification(self, user_response: str) -> Tuple[bool, str]:
        """Continue clarification with user's response

        Returns:
            (is_clear, message) - If clear, message is structured query; if not, it's another question
        """
        if not self.context:
            raise ValueError("No clarification context - call start_clarification first")

        log_debug("QuestionClarifier: Continue clarification", {
            "user_response": user_response,
            "exchange_count": len(self.context.conversation_history)
        })

        # Build conversation with context
        messages = self._build_clarification_prompt(
            user_response,
            history=self.context.conversation_history
        )

        log_debug("QuestionClarifier: Continuation prompt sent to LLM", {
            "user_response": user_response,
            "messages": messages,
            "message_count": len(messages),
            "conversation_history_length": len(self.context.conversation_history)
        })

        response = await self.llm.chat(messages)

        log_debug("QuestionClarifier: LLM Response received (continuation)", {
            "user_response": user_response,
            "response": response,
            "response_length": len(response) if response else 0
        })

        if not response:
            # Fallback: use accumulated information
            combined = f"{self.context.original_question}. {user_response}"
            self.context.is_clarified = True
            self.context.final_structured_query = combined
            log_debug("QuestionClarifier: Empty response, using fallback", {
                "combined_query": combined
            })
            return True, combined

        # Check if now clear
        if response.strip().upper().startswith("CLEAR:"):
            structured_query = response[6:].strip()
            self.context.is_clarified = True
            self.context.final_structured_query = structured_query
            self.context.add_exchange(user_response, response)
            logger.info(f"Question clarified: {structured_query}")
            log_debug("QuestionClarifier: Question now CLEAR after clarification", {
                "original_question": self.context.original_question,
                "user_response": user_response,
                "structured_query": structured_query,
                "total_exchanges": len(self.context.conversation_history)
            })
            return True, structured_query

        # Still needs more clarification
        self.context.add_exchange(user_response, response)
        logger.info(f"Further clarification needed: {response}")
        log_debug("QuestionClarifier: Still needs more clarification", {
            "user_response": user_response,
            "next_clarifying_question": response,
            "total_exchanges": len(self.context.conversation_history)
        })
        return False, response

    def get_final_query(self) -> Optional[str]:
        """Get the final structured query after clarification"""
        if self.context and self.context.is_clarified:
            return self.context.final_structured_query
        return None

    def get_context_summary(self) -> Dict[str, Any]:
        """Get summary of clarification process"""
        if not self.context:
            return {}

        return {
            "original_question": self.context.original_question,
            "exchanges": len(self.context.conversation_history),
            "is_clarified": self.context.is_clarified,
            "final_query": self.context.final_structured_query
        }


async def clarify_question(llm_service, question: str, schema: Dict[str, List[str]]) -> Tuple[
    bool, str, QuestionClarifier]:
    """Convenience function to start question clarification

    Returns:
        (is_clear, message, clarifier_instance)
    """
    clarifier = QuestionClarifier(llm_service, schema)
    is_clear, message = await clarifier.start_clarification(question)
    return is_clear, message, clarifier
