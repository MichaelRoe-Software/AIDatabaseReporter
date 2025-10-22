"""LangChain Agent with SQL Tools

Uses LangChain's agent framework to orchestrate SQL query generation,
execution, and refinement with proper tool integration.
"""

from typing import Dict, List, Tuple, Union
from langchain.agents import AgentExecutor
from langchain_core.agents import AgentAction, AgentFinish
from langchain_core.messages import AIMessage, HumanMessage, BaseMessage
from langchain_core.tools import Tool
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.runnables import RunnablePassthrough
from langchain_core.output_parsers import BaseOutputParser
from app.services.db import execute_query, log_query, validate_sql
from app.services.sql_service import extract_sql
from app.services.logger_service import log_debug
import json
import re
import logging

logger = logging.getLogger(__name__)


def format_agent_scratchpad(intermediate_steps: List[Tuple[AgentAction, str]]) -> List[BaseMessage]:
    """Format intermediate steps as messages for agent scratchpad

    Args:
        intermediate_steps: List of (action, observation) tuples

    Returns:
        List of formatted messages
    """
    messages = []
    for action, observation in intermediate_steps:
        messages.append(AIMessage(content=f"Action: {action.tool}\nAction Input: {action.tool_input}"))
        messages.append(HumanMessage(content=f"Observation: {observation}"))
    return messages


class StructuredChatOutputParser(BaseOutputParser):
    """Output parser for structured chat format"""

    def parse(self, text: str) -> Union[AgentAction, AgentFinish]:
        """Parse LLM output to extract action or final answer

        Args:
            text: Raw LLM output text

        Returns:
            AgentAction or AgentFinish
        """
        # Check for final answer
        if "Final Answer:" in text:
            return AgentFinish(
                return_values={"output": text.split("Final Answer:")[-1].strip()},
                log=text,
            )

        # Parse action format: Action: tool_name
        action_match = re.search(r"Action:\s*(\w+)", text, re.IGNORECASE)
        if not action_match:
            # If no action found, treat as final answer
            return AgentFinish(
                return_values={"output": text.strip()},
                log=text,
            )

        action = action_match.group(1)

        # Parse action input
        action_input_match = re.search(r"Action Input:\s*(.+?)(?:\n|$)", text, re.IGNORECASE | re.DOTALL)
        if action_input_match:
            action_input = action_input_match.group(1).strip()
        else:
            action_input = ""

        return AgentAction(tool=action, tool_input=action_input, log=text)


class SQLQueryTool:
    """Tool for executing SQL queries safely"""

    def __init__(self, schema: Dict[str, List[str]]):
        self.schema = schema

    def run(self, query: str) -> str:
        """Execute a SQL query and return results

        Args:
            query: SQL SELECT query to execute

        Returns:
            JSON string of results or error message
        """
        try:
            # Extract SQL from any wrapper text
            cleaned_sql = extract_sql(query)

            # Validate it's a SELECT query
            if not cleaned_sql.lower().lstrip().startswith("select"):
                return f"Error: Only SELECT queries allowed. Got: {cleaned_sql[:100]}"

            # Additional safety check
            if not validate_sql(cleaned_sql):
                return "Error: Query contains forbidden operations (INSERT/UPDATE/DELETE/DROP/ALTER/CREATE)"

            # Execute query
            log_query(cleaned_sql)
            results = execute_query(cleaned_sql)
            log_debug("SQL tool executed query", {"row_count": len(results)})

            # Return compact JSON
            if len(results) > 50:
                return json.dumps({
                    "row_count": len(results),
                    "sample": results[:50],
                    "note": f"Showing first 50 of {len(results)} rows"
                }, indent=None)
            else:
                return json.dumps({"row_count": len(results), "data": results}, indent=None)

        except Exception as e:
            error_msg = f"Query execution error: {str(e)}"
            log_debug("SQL tool error", {"error": error_msg})
            return error_msg


class SchemaInspectionTool:
    """Tool for inspecting database schema"""

    def __init__(self, schema: Dict[str, List[str]]):
        self.schema = schema

    def run(self, table_name: str = "") -> str:
        """Get schema information for tables

        Args:
            table_name: Specific table name or empty for all tables

        Returns:
            Schema information in compact format
        """
        if table_name:
            table_name = table_name.strip().lower()
            if table_name in self.schema:
                cols = ",".join(self.schema[table_name])
                return f"{table_name}({cols})"
            else:
                available = ", ".join(self.schema.keys())
                return f"Table '{table_name}' not found. Available: {available}"

        # Return all tables in compact format
        lines = []
        for table, columns in self.schema.items():
            cols = ",".join(columns)
            lines.append(f"{table}({cols})")
        return " | ".join(lines)


def create_sql_agent(llm, schema: Dict[str, List[str]]) -> AgentExecutor:
    """Create a LangChain agent with SQL tools

    Args:
        llm: LangChain LLM instance
        schema: Database schema dict

    Returns:
        Configured AgentExecutor
    """
    # Create tools
    sql_tool = SQLQueryTool(schema)
    schema_tool = SchemaInspectionTool(schema)

    tools = [
        Tool(
            name="execute_sql",
            description="Execute a MySQL SELECT query and get results. Input should be a valid SELECT statement. Returns JSON with results or error message.",
            func=sql_tool.run
        ),
        Tool(
            name="inspect_schema",
            description="Get database schema information. Input: table name (optional). Returns schema in format: table(col1,col2,col3)",
            func=schema_tool.run
        )
    ]

    # Create agent prompt with proper scratchpad handling
    prompt = ChatPromptTemplate.from_messages([
        ("system", """You are a MySQL database assistant. Help answer questions by querying the database.

Available tools:
- execute_sql: Execute a MySQL SELECT query and get results. Input should be a valid SELECT statement.
- inspect_schema: Get database schema information. Input: table name (optional).

CRITICAL RULES:
1. Table names are LOWERCASE and case-sensitive
2. ONLY SELECT queries (no INSERT/UPDATE/DELETE/DROP/ALTER/CREATE)
3. Always check schema first if unsure about table/column names
4. Learn from query errors and retry with corrections

Schema overview: {schema_compact}

To use a tool, respond with:
Action: tool_name
Action Input: input_value

When you have the final answer, respond with:
Final Answer: your answer here"""),
        MessagesPlaceholder(variable_name="chat_history", optional=True),
        ("human", "{input}"),
        MessagesPlaceholder(variable_name="agent_scratchpad"),
    ])

    # Create the agent chain manually with proper scratchpad formatting
    agent = (
        RunnablePassthrough.assign(
            agent_scratchpad=lambda x: format_agent_scratchpad(x.get("intermediate_steps", []))
        )
        | prompt
        | llm
        | StructuredChatOutputParser()
    )

    # Create executor with config
    agent_executor = AgentExecutor(
        agent=agent,
        tools=tools,
        verbose=True,
        max_iterations=5,
        max_execution_time=300,
        handle_parsing_errors=True,
        return_intermediate_steps=True
    )

    return agent_executor


async def run_sql_agent(llm, user_question: str, schema: Dict[str, List[str]]) -> str:
    """Run the SQL agent to answer a question

    Args:
        llm: LangChain LLM instance
        user_question: User's question
        schema: Database schema

    Returns:
        Answer or error message
    """
    try:
        # Create agent
        agent_executor = create_sql_agent(llm, schema)

        # Prepare schema context
        schema_compact = " | ".join([
            f"{table}({','.join(columns)})"
            for table, columns in schema.items()
        ])

        # Run agent
        log_debug("Starting SQL agent", {"question": user_question})
        result = await agent_executor.ainvoke({
            "input": user_question,
            "schema_compact": schema_compact
        })

        log_debug("SQL agent completed", {
            "steps": len(result.get("intermediate_steps", []))
        })

        return result.get("output", "No response from agent")

    except Exception as e:
        error_msg = f"Agent execution error: {str(e)}"
        log_debug("SQL agent error", {"error": error_msg})
        return f"I encountered an error while processing your question: {error_msg}"
