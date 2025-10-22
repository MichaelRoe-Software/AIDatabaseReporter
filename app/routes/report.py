from fastapi import APIRouter, HTTPException, Request
from app.services.agent import agent_loop_csv
import logging
from typing import Any, Dict

logger = logging.getLogger(__name__)
router = APIRouter()

@router.post("/report")
async def create_report(request: Request) -> Dict[str, Any]:
    """Generate a persisted text report + optional CSV."""
    try:
        data = await request.json()
        user_question = data.get("content")

        if not user_question:
            raise HTTPException(status_code=400, detail="Content parameter is required")

        report_id, csv_path = await agent_loop_csv(user_question)

        if csv_path:
            return {
                "message": f"Report created at ./reports/{report_id}.txt and CSV at {csv_path}",
                "report_id": report_id,
                "csv_path": csv_path
            }
        else:
            return {
                "message": f"Report created at ./reports/{report_id}.txt",
                "report_id": report_id
            }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in report endpoint: {e}")
        raise HTTPException(status_code=500, detail=str(e))
