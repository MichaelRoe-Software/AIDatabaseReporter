"""Centralized configuration loader for environment variables.

This module reads and validates environment variables exactly once so that
other modules can import settings without re-running dotenv logic.

Design Pattern: Singleton Configuration
- Settings loaded once at module import time
- Immutable dataclass prevents accidental modification
- Type-safe with sensible defaults
- Single source of truth for all configuration
"""
from __future__ import annotations
import os
from dataclasses import dataclass
from dotenv import load_dotenv
from typing import Optional

# Load .env file if present (does nothing if already loaded)
load_dotenv()

@dataclass(frozen=True)  # frozen=True makes this immutable
class Settings:
    """Application configuration loaded from environment variables.

    All settings have sensible defaults except database credentials.
    """
    # ===== Database Configuration =====
    mysql_host: str
    mysql_port: int
    mysql_user: str
    mysql_password: str
    mysql_database: str

    # ===== LLM (Large Language Model) Configuration =====
    llm_api_url: str           # Full URL to chat completions endpoint
    llm_api_token: Optional[str]  # Bearer token (None if not required)
    llm_model: str             # Model identifier (e.g., llama3:latest)
    llm_timeout: int           # Request timeout in seconds
    llm_temperature: float     # Randomness: 0.0 (deterministic) to 1.0 (creative)

    # ===== Application Paths =====
    reports_path: str          # Where to save generated reports & CSV files
    logs_path: str             # Where to save application logs

    # ===== Feature Flags =====
    debug_mode: bool           # Enable verbose debug logging
    use_langchain: bool        # Use LangChain components (agents, memory, tools)
    langchain_agent_mode: bool # Use LangChain agent (True) or memory mode (False)


def _bool(val: str | None, default: bool = False) -> bool:
    """Convert string environment variable to boolean.

    Recognizes: '1', 'true', 'yes', 'on' as True (case-insensitive)
    Everything else is False
    """
    if val is None:
        return default
    return val.lower() in {"1", "true", "yes", "on"}


def load_settings() -> Settings:
    """Load and validate configuration from environment variables.

    Called once at module initialization time.
    """
    return Settings(
        # Database settings (required for operation)
        mysql_host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        mysql_port=int(os.getenv("MYSQL_PORT", "3306")),
        mysql_user=os.getenv("MYSQL_USER", "root"),
        mysql_password=os.getenv("MYSQL_PASSWORD", ""),
        mysql_database=os.getenv("MYSQL_DATABASE", ""),

        # LLM settings (required for query generation)
        llm_api_url=os.getenv("LLM_API_URL", "http://localhost:11434/api/chat/completions"),
        llm_api_token=os.getenv("LLM_API_TOKEN"),  # Optional, can be None
        llm_model=os.getenv("LLM_MODEL", "llama3:latest"),
        llm_timeout=int(os.getenv("LLM_TIMEOUT", "1200")),  # 20 minutes default
        llm_temperature=float(os.getenv("LLM_TEMPERATURE", "0.2")),

        # Path settings (sensible defaults for local development)
        reports_path=os.getenv("REPORTS_PATH", "./reports"),
        logs_path=os.getenv("LOGS_PATH", "./logs"),

        # Debug mode (default off for safety)
        debug_mode=_bool(os.getenv("DEBUG_MODE"), False),
        # LangChain settings
        use_langchain=_bool(os.getenv("USE_LANGCHAIN"), False),
        langchain_agent_mode=_bool(os.getenv("LANGCHAIN_AGENT_MODE"), True),
    )

# ===== Singleton Instance =====
# This is loaded once when the module is first imported
# All other modules should import SETTINGS, not call load_settings()
SETTINGS = load_settings()
