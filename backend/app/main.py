"""FastAPI application entry point: ``uvicorn app.main:app``."""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import analysis, ask, cleaning, dashboard, datasets, profile, usage
from app.config import settings
from app.core import sessions
from app.errors import install_error_handlers

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("app")


SWEEP_SECONDS = 3600


def _sweep_forever(stop: threading.Event) -> None:
    """Delete expired sessions at startup and every hour, so disk use stays bounded."""
    while not stop.is_set():
        try:
            removed = sessions.cleanup_expired()
            if removed:
                logger.info("Removed %d expired sessions", removed)
        except Exception:
            logger.exception("Session sweep failed")
        stop.wait(SWEEP_SECONDS)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    stop = threading.Event()
    threading.Thread(target=_sweep_forever, args=(stop,), daemon=True, name="session-sweep").start()
    yield
    stop.set()


def create_app() -> FastAPI:
    app = FastAPI(title="Data Briefing API", version="2.0.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
    )
    install_error_handlers(app)

    api = APIRouter(prefix="/api")

    @api.get("/health", tags=["health"])
    def health() -> dict[str, object]:
        return {"status": "ok", "model": settings.claude_model, "ai_enabled": settings.ai_enabled}

    api.include_router(datasets.router)
    api.include_router(profile.router)
    api.include_router(cleaning.router)
    api.include_router(analysis.router)
    api.include_router(ask.router)
    api.include_router(dashboard.router)
    api.include_router(usage.router)
    app.include_router(api)

    if not os.getenv("ANTHROPIC_API_KEY"):
        logger.warning("ANTHROPIC_API_KEY is not set: AI steps will fail.")
    return app


app = create_app()
