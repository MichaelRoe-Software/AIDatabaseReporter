from fastapi import APIRouter, HTTPException
from app.services.db import get_schema, refresh_schema
import logging
from typing import Any, Dict

logger = logging.getLogger(__name__)
router = APIRouter()

@router.get("/schema")
async def schema() -> Dict[str, Any]:
    """Return cached schema (table -> columns)."""
    try:
        return {"schema": get_schema()}
    except Exception as e:
        logger.error(f"Error in schema endpoint: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/schema/refresh")
async def schema_refresh() -> Dict[str, Any]:
    """Refresh cached schema after DB changes or connectivity restoration."""
    try:
        new_schema = refresh_schema()
        return {"schema": new_schema, "tables": len(new_schema)}
    except Exception as e:
        logger.error(f"Error refreshing schema: {e}")
        raise HTTPException(status_code=500, detail=str(e))
