from fastapi import APIRouter, HTTPException, Request
from app.services.agent_query import ai_query_response
from app.services.agent_query_langchain import ai_query_response_langchain
from app.config import SETTINGS
import logging
from typing import Any, Dict

logger = logging.getLogger(__name__)
router = APIRouter()

@router.post("/query")
async def query_db(request: Request) -> Dict[str, Any]:
    """Natural language question -> answered using iterative SQL generation.

    Supports both traditional and LangChain-enhanced modes based on configuration.
    """
    try:
        data = await request.json()
        user_question = data.get("query")

        if not user_question:
            raise HTTPException(status_code=400, detail="Query parameter is required")

        # Choose implementation based on configuration
        if SETTINGS.use_langchain:
            logger.info(f"Using LangChain mode (agent={SETTINGS.langchain_agent_mode})")
            summary = await ai_query_response_langchain(
                user_question,
                use_agent=SETTINGS.langchain_agent_mode
            )
        else:
            logger.info("Using traditional mode")
            summary = await ai_query_response(user_question)

        return {"result": summary}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in query endpoint: {e}")
        raise HTTPException(status_code=500, detail=str(e))
