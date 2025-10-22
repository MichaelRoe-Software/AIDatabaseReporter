"""Database connectivity and utility helpers.

Responsibilities:
- Build a SQLAlchemy engine using environment / configuration values (via config.SETTINGS)
- Provide safe query execution with automatic LIMIT enforcement
- Cache and refresh schema introspection
- Persist reports and append query logs
"""

# DB connection and helpers
import os
from sqlalchemy import create_engine, text, inspect
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import QueuePool
from dotenv import load_dotenv
from functools import lru_cache
import logging
from app.config import SETTINGS

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Replace direct env constants with settings (retain old names for backward compatibility)
MYSQL_HOST = SETTINGS.mysql_host
MYSQL_PORT = str(SETTINGS.mysql_port)
MYSQL_USER = SETTINGS.mysql_user
MYSQL_PASSWORD = SETTINGS.mysql_password
MYSQL_DATABASE = SETTINGS.mysql_database
REPORTS_PATH = SETTINGS.reports_path
LOGS_PATH = SETTINGS.logs_path
DEBUG_MODE = SETTINGS.debug_mode

DB_URL = f"mysql://{MYSQL_USER}:{MYSQL_PASSWORD}@{MYSQL_HOST}:{MYSQL_PORT}/{MYSQL_DATABASE}"  # noqa: E501
engine = create_engine(
    DB_URL,
    poolclass=QueuePool,
    pool_size=5,
    max_overflow=10,
    pool_pre_ping=True,
    pool_recycle=3600
)
Session = sessionmaker(bind=engine)

def validate_sql(sql: str) -> bool:
    """Return True if the SQL is read-only (basic keyword blacklist with word boundaries)."""
    import re
    sql_lower = sql.lower()

    # List of forbidden SQL commands (write operations)
    forbidden = ["drop", "delete", "truncate", "alter", "insert", "update", "create"]

    # Use word boundaries to avoid false positives with column names like 'deleted_at'
    # \b ensures we match whole words only
    for word in forbidden:
        # Match the word as a standalone SQL keyword, not part of another word
        pattern = r'\b' + word + r'\b'
        if re.search(pattern, sql_lower):
            return False

    return True

def execute_query(sql: str, limit: int = 10000):
    """Execute a (read-only) SQL query and return list of row dicts.

    A LIMIT clause is appended if missing to protect against unbounded result
    sets. This is a safety mechanism – callers can request a smaller limit
    explicitly by adding their own LIMIT.
    """
    if not validate_sql(sql):
        raise ValueError("Query contains forbidden operations")

    # Add LIMIT if not present to prevent large result sets
    sql_lower = sql.lower().strip()
    if "limit" not in sql_lower and sql_lower.startswith("select"):
        sql = f"{sql.rstrip(';')} LIMIT {limit}"

    try:
        with engine.connect() as conn:
            result = conn.execute(text(sql))
            return [dict(row._mapping) for row in result]
    except Exception as e:
        logger.error(f"Query execution error: {e}")
        raise

def log_query(sql: str):
    """Append a raw SQL statement to the rolling queries log."""
    try:
        os.makedirs(LOGS_PATH, exist_ok=True)
        with open(os.path.join(LOGS_PATH, "queries.log"), "a", encoding="utf-8") as f:
            from datetime import datetime
            timestamp = datetime.now().isoformat()
            f.write(f"[{timestamp}] {sql}\n")
    except Exception as e:
        logger.error(f"Failed to log query: {e}")

@lru_cache(maxsize=1)
def get_schema():
    """Introspect and cache the database schema (tables -> column list).

    Uses an LRU cache of size 1; call refresh_schema() to force reload.
    Returns an empty dict on failure (callers should handle empty schema explicitly).
    """
    try:
        inspector = inspect(engine)
        schema = {}
        for table in inspector.get_table_names():
            columns = inspector.get_columns(table)
            schema[table] = [col["name"] for col in columns]
        logger.info(f"Schema cached: {len(schema)} tables")
        return schema
    except Exception as e:
        logger.error(f"Failed to get schema: {e}")
        return {}

def refresh_schema():
    """Clear cached schema and attempt to reload it. Returns new schema dict."""
    try:
        get_schema.cache_clear()  # type: ignore[attr-defined]
    except Exception:
        pass
    return get_schema()

def save_report(content: str) -> str:
    """Persist a textual report to disk and log its creation.

    Returns the generated report_id (UUID4 string).
    """
    import uuid
    try:
        os.makedirs(REPORTS_PATH, exist_ok=True)
        report_id = str(uuid.uuid4())
        path = os.path.join(REPORTS_PATH, f"{report_id}.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        os.makedirs(LOGS_PATH, exist_ok=True)
        with open(os.path.join(LOGS_PATH, "reports.log"), "a", encoding="utf-8") as f:
            from datetime import datetime
            timestamp = datetime.now().isoformat()
            f.write(f"[{timestamp}] {report_id}: {path}\n")
        return report_id
    except Exception as e:
        logger.error(f"Failed to save report: {e}")
        raise
