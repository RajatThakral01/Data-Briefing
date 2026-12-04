"""User-facing errors.

Anything raised as ``AppError`` reaches the browser as
``{"error": {"code": ..., "message": ...}}`` with a message written for a
non-technical reader. Any other exception becomes a generic message; its
details go to the server log only.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)


class AppError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class NotFoundError(AppError):
    def __init__(self, message: str = "We couldn't find that.") -> None:
        super().__init__("not_found", message, 404)


class SessionExpiredError(AppError):
    def __init__(self) -> None:
        super().__init__(
            "session_expired",
            "This analysis has expired. Please upload your file again.",
            404,
        )


def _payload(code: str, message: str) -> dict:
    return {"error": {"code": code, "message": message}}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content=_payload(exc.code, exc.message))

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        logger.info("Request validation failed: %s", exc.errors())
        return JSONResponse(
            status_code=422,
            content=_payload("invalid_request", "Something in that request wasn't right."),
        )

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error", exc_info=exc)
        return JSONResponse(
            status_code=500,
            content=_payload("internal_error", "Something went wrong on our side. Please try again."),
        )
