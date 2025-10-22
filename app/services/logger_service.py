"""Structured logging helpers used across services.

Only writes verbose debug output when SETTINGS.debug_mode is True.
"""
import os
import json
import logging
from datetime import datetime
from typing import Any, Mapping, Sequence
from app.config import SETTINGS

logger = logging.getLogger(__name__)

LOGS_PATH = SETTINGS.logs_path
DEBUG_MODE = SETTINGS.debug_mode

def _serialize(data: Any) -> str:
    if data is None:
        return ""
    if isinstance(data, (str, int, float, bool)):
        return str(data)
    if isinstance(data, (Mapping, Sequence)):
        try:
            return json.dumps(data, indent=2, default=str)
        except Exception:
            return str(data)
    return str(data)

def log_debug(message: str, data: Any = None) -> None:
    """Append a debug entry to debug.log if DEBUG_MODE is active."""
    if not DEBUG_MODE:
        return
    try:
        os.makedirs(LOGS_PATH, exist_ok=True)
        timestamp = datetime.now().isoformat()
        with open(os.path.join(LOGS_PATH, "debug.log"), "a", encoding="utf-8") as f:
            f.write(f"\n{'='*80}\n[{timestamp}] {message}\n")
            if data is not None:
                f.write(_serialize(data))
            f.write(f"\n{'='*80}\n")
    except Exception as e:
        logger.error(f"Failed to log debug info: {e}")

def log_schema(schema: Any) -> None:
    """Persist the current schema snapshot to schema.log (overwrites)."""
    try:
        os.makedirs(LOGS_PATH, exist_ok=True)
        with open(os.path.join(LOGS_PATH, "schema.log"), "w", encoding="utf-8") as f:
            f.write(_serialize(schema))
    except Exception as e:
        logger.error(f"Failed to log schema: {e}")
