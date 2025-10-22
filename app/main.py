"""FastAPI application entry point.

Provides:
- Lifespan management (startup LLM health probe, graceful shutdown)
- Router registration
- Basic health endpoints
"""

from fastapi import FastAPI
from contextlib import asynccontextmanager
from app.routes import query, report, schema, test, chat_query
from app.services.llm import cleanup_client, check_llm_health
import logging
from typing import AsyncIterator

logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Startup - check LLM health
    logger.info("Starting up AI Database Reporter...")
    is_healthy, health_message = await check_llm_health()
    if is_healthy:
        logger.info(f"✓ LLM is healthy: {health_message}")
    else:
        logger.warning(f"⚠ LLM health check failed at startup: {health_message}")
        logger.warning("Application will continue but queries may fail")

    yield

    # Shutdown
    logger.info("Shutting down AI Database Reporter...")
    await cleanup_client()

app = FastAPI(
    title="AI Database Reporter",
    description="AI-powered database query and reporting system",
    version="1.0.0",
    lifespan=lifespan
)

app.include_router(query.router, tags=["Query"])
app.include_router(report.router, tags=["Report"])
app.include_router(schema.router, tags=["Schema"])
app.include_router(test.router, tags=["Test"])
app.include_router(chat_query.router, tags=["Chat"])

@app.get("/", tags=["Health"])
async def health_check() -> dict:
    """Simple process liveness check."""
    return {"status": "healthy", "message": "AI Database Reporter is running"}

@app.get("/llm-health", tags=["Health"])
async def llm_health_check() -> dict:
    """On-demand LLM health probe (may incur latency)."""
    is_healthy, message = await check_llm_health()
    return {"status": "healthy" if is_healthy else "unhealthy", "message": message}
