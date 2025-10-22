"""CSV export helper.

Persists result sets (list[dict]) to a timestamped CSV file.
"""

import os
import csv
import uuid
import logging
from typing import List, Dict, Optional, Any
from app.config import SETTINGS

logger = logging.getLogger(__name__)

REPORTS_PATH = SETTINGS.reports_path

def save_csv(data: List[Dict[str, Any]], base_name: str) -> Optional[str]:
    """Persist a list of row dictionaries to CSV.

    Parameters
    ----------
    data : list[dict]
        Query result rows.
    base_name : str
        Identifier (typically report_id) used as filename prefix.
    """
    if not data or not isinstance(data, list) or not data[0]:  # Empty / invalid
        return None
    report_suffix = str(uuid.uuid4())
    os.makedirs(REPORTS_PATH, exist_ok=True)
    csv_path = os.path.join(REPORTS_PATH, f"{base_name}_{report_suffix}.csv")
    try:
        first = data[0]
        if not isinstance(first, dict):
            logger.warning("CSV export skipped: first row is not a dict")
            return None
        with open(csv_path, "w", newline='', encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=first.keys())
            writer.writeheader()
            writer.writerows(data)
        return csv_path
    except Exception as e:
        logger.error(f"Failed to save CSV: {e}")
        return None
