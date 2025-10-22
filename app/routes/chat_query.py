"""Chat Query Route with Question Clarification

Handles conversational query clarification before executing database queries.
Allows the AI to ask follow-up questions to resolve ambiguities.
"""
from fastapi import APIRouter, HTTPException, Request
from app.services.question_clarifier import QuestionClarifier
from app.services.langchain_llm import get_llm_service
from app.services.agent_query import ai_query_response
from app.services.agent_query_langchain import ai_query_response_langchain
from app.services.db import get_schema
from app.services.logger_service import log_debug
from app.config import SETTINGS
import logging
from typing import Any, Dict
import uuid
import json

logger = logging.getLogger(__name__)
router = APIRouter()

# Store active clarification sessions
# In production, use Redis or database
active_sessions: Dict[str, QuestionClarifier] = {}


@router.post("/query/chat")
async def chat_query(request: Request) -> Dict[str, Any]:
    """Interactive query with clarification support

    Request body:
    {
        "question": "User's question",
        "session_id": "optional - for continuing conversation",
        "user_response": "optional - response to clarifying question"
    }

    Response:
    {
        "status": "needs_clarification" | "clarified" | "completed",
        "message": "AI message",
        "session_id": "session identifier",
        "structured_query": "optional - final structured query",
        "result": "optional - query result if completed"
    }
    """
    try:
        data = await request.json()
        question = data.get("question")
        session_id = data.get("session_id")
        user_response = data.get("user_response")

        log_debug("Chat Query Request Received", {
            "question": question,
            "session_id": session_id,
            "user_response": user_response,
            "has_existing_session": session_id in active_sessions if session_id else False
        })

        if not question and not user_response:
            raise HTTPException(status_code=400, detail="Either 'question' or 'user_response' required")

        # Get schema
        schema = get_schema()
        if not schema:
            log_debug("Chat Query: Schema unavailable", {"error": "Database schema not available"})
            return {
                "status": "error",
                "message": "Database schema not available. Please check database connection."
            }

        log_debug("Chat Query: Schema loaded", {
            "table_count": len(schema),
            "tables": list(schema.keys())
        })

        # Get LLM service
        llm_service = get_llm_service()

        # Handle new question or continue existing conversation
        if session_id and session_id in active_sessions:
            # Continue existing clarification
            clarifier = active_sessions[session_id]
            logger.info(f"Continuing clarification for session {session_id}")

            log_debug("Chat Query: Continuing clarification", {
                "session_id": session_id,
                "user_input": user_response or question,
                "conversation_history": clarifier.get_context_summary()
            })

            is_clear, message = await clarifier.continue_clarification(user_response or question)

            log_debug("Chat Query: Clarification continuation result", {
                "session_id": session_id,
                "is_clear": is_clear,
                "ai_message": message
            })
        else:
            # Start new clarification
            session_id = str(uuid.uuid4())
            clarifier = QuestionClarifier(llm_service, schema)
            active_sessions[session_id] = clarifier

            logger.info(f"Starting new clarification session {session_id}")

            log_debug("Chat Query: Starting new clarification", {
                "session_id": session_id,
                "original_question": question
            })

            is_clear, message = await clarifier.start_clarification(question)

            log_debug("Chat Query: Initial clarification result", {
                "session_id": session_id,
                "is_clear": is_clear,
                "ai_message": message
            })

        # If question is now clear, execute the query
        if is_clear:
            structured_query = clarifier.get_final_query() or message
            logger.info(f"Question clarified: {structured_query}")

            log_debug("Chat Query: Question clarified, executing query", {
                "session_id": session_id,
                "structured_query": structured_query,
                "use_langchain": SETTINGS.use_langchain,
                "langchain_agent_mode": SETTINGS.langchain_agent_mode if SETTINGS.use_langchain else None
            })

            # Clean up session
            if session_id in active_sessions:
                del active_sessions[session_id]

            # Execute the actual query
            try:
                if SETTINGS.use_langchain:
                    log_debug("Chat Query: Executing with LangChain", {
                        "agent_mode": SETTINGS.langchain_agent_mode
                    })
                    result = await ai_query_response_langchain(
                        structured_query,
                        use_agent=SETTINGS.langchain_agent_mode
                    )
                else:
                    log_debug("Chat Query: Executing with standard agent", {})
                    result = await ai_query_response(structured_query)

                log_debug("Chat Query: Query executed successfully", {
                    "session_id": session_id,
                    "result_preview": str(result)[:500] if result else None
                })

                return {
                    "status": "completed",
                    "message": "Query executed successfully",
                    "structured_query": structured_query,
                    "result": result
                }
            except Exception as e:
                logger.error(f"Query execution failed: {e}")
                log_debug("Chat Query: Query execution failed", {
                    "session_id": session_id,
                    "structured_query": structured_query,
                    "error": str(e),
                    "error_type": type(e).__name__
                })
                return {
                    "status": "error",
                    "message": f"Query execution failed: {str(e)}",
                    "structured_query": structured_query
                }
        else:
            # Still needs clarification
            log_debug("Chat Query: Still needs clarification", {
                "session_id": session_id,
                "clarifying_question": message
            })
            return {
                "status": "needs_clarification",
                "message": message,
                "session_id": session_id
            }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in chat query endpoint: {e}")
        log_debug("Chat Query: Unexpected error", {
            "error": str(e),
            "error_type": type(e).__name__
        })
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/query/chat/sessions")
async def get_active_sessions() -> Dict[str, Any]:
    """Get count of active clarification sessions (for monitoring)"""
    return {
        "active_sessions": len(active_sessions),
        "session_ids": list(active_sessions.keys())
    }


@router.delete("/query/chat/sessions/{session_id}")
async def clear_session(session_id: str) -> Dict[str, Any]:
    """Clear a specific clarification session"""
    if session_id in active_sessions:
        del active_sessions[session_id]
        return {"message": f"Session {session_id} cleared"}
    return {"message": f"Session {session_id} not found"}
