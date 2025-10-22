"""Utilities for extracting a usable SQL statement from a variety of LLM response formats.

The LLM may return:
- Plain SQL
- JSON containing a `sql` field
- Markdown fenced code blocks (``` or ```json)
- Explanatory text surrounding the SQL
This module normalises those into a clean SQL string suitable for execution.
"""

import json
from typing import Optional

# Keywords used to heuristically determine the boundary of a SQL snippet when
# the model returns surrounding narrative text.
_SQL_KEYWORDS = [
    "SELECT", "FROM", "JOIN", "WHERE", "GROUP", "ORDER", "LIMIT", "AND",
    "OR", "ON", "AS", "INNER", "LEFT", "RIGHT", "OUTER"
]

def extract_sql(response: str) -> str:
    """Extract SQL from an LLM response.

    Strategy (in order):
      1. Attempt to parse top-level JSON and read `sql` field.
      2. Search for fenced code blocks containing JSON and parse `sql`.
      3. Strip markdown fences if present.
      4. If response contains explanatory text, isolate lines from first SELECT onward.

    Parameters
    ----------
    response : str
        Raw content returned by the LLM.

    Returns
    -------
    str
        Best-effort cleaned SQL string (possibly empty if nothing usable found).
    """
    if not response:
        return ""

    # 1. Direct JSON parse trial
    try:
        resp_json = json.loads(response)
        sql = (resp_json.get("sql") or "").strip()
        if sql:
            return sql
    except Exception:
        pass  # Not JSON – continue

    # 2. Look for fenced blocks that might contain JSON with a sql field
    if "```" in response:
        try:
            # Split on first fence then attempt parse of next block
            after_first_fence = response.split("```", 1)[1]
            possible_block = after_first_fence.split("```", 1)[0].strip()
            # Remove optional language hint like 'json' on first line
            lines = possible_block.splitlines()
            if lines and lines[0].lower().strip() in {"json", "sql"}:
                possible_block = "\n".join(lines[1:]).strip()
            try:
                parsed = json.loads(possible_block)
                sql = (parsed.get("sql") or "").strip()
                if sql:
                    return sql
            except Exception:
                # Not JSON; could already be bare SQL inside the block
                if "select" in possible_block.lower():
                    return possible_block
        except Exception:
            pass

    cleaned = response.strip()

    # 3. Remove surrounding triple backticks if still present
    if cleaned.startswith("```"):
        cleaned = cleaned[3:]
    if cleaned.endswith("```"):
        cleaned = cleaned[:-3]

    cleaned = cleaned.strip()

    # 4. If the content does not start with SELECT, attempt to isolate the SQL portion
    if cleaned and not cleaned.upper().lstrip().startswith("SELECT"):
        lines = cleaned.splitlines()
        sql_lines = []
        found_select = False
        for line in lines:
            upper = line.upper()
            if not found_select and "SELECT" in upper:
                found_select = True
            if found_select:
                sql_lines.append(line)
                # Heuristic exit: break when line looks like narrative after a SQL block
                if (upper and not any(k in upper for k in _SQL_KEYWORDS)) and not line.strip().endswith(","):
                    # Remove the trailing narrative line
                    sql_lines.pop()
                    break
        if sql_lines:
            cleaned = "\n".join(sql_lines).strip()

    return cleaned.strip()
