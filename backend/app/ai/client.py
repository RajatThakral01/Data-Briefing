"""The single gateway to Claude.

Every model call in the product goes through ``generate_structured``: Claude
Haiku 5.5 with adaptive thinking and a Pydantic schema for the answer. It
records real token usage and cost in the audit log, and turns API failures into
one plain-language ``AIUnavailableError``.

Callers are responsible for passing only privacy-safe content (see
``app.privacy``); this module does not inspect prompts.
"""

from __future__ import annotations

import logging
import time
from typing import Any, TypeVar

import anthropic
from pydantic import BaseModel

from app.ai import audit
from app.config import settings
from app.core import limits
from app.errors import AppError

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

DEFAULT_MAX_TOKENS = 8000  # includes room for adaptive thinking


class AIUnavailableError(AppError):
    def __init__(
        self, message: str = "Our AI assistant is unavailable right now. Please try again in a minute."
    ) -> None:
        super().__init__("ai_unavailable", message, 503)


_client: Any = None


def _get_client() -> Any:
    global _client
    if _client is None:
        _client = anthropic.Anthropic(timeout=settings.claude_timeout_seconds, max_retries=2)
    return _client


def set_client(client: Any) -> None:
    """Swap the Anthropic client (tests pass a fake)."""
    global _client
    _client = client


def _request(prompt: str, system: str | None, max_tokens: int, effort: str) -> dict[str, Any]:
    if not prompt or not prompt.strip():
        raise ValueError("Prompt cannot be empty.")
    kwargs: dict[str, Any] = {
        "model": settings.claude_model,
        "max_tokens": max_tokens,
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": effort},
        "messages": [{"role": "user", "content": prompt}],
    }
    if system:
        kwargs["system"] = system
    return kwargs


def _usage(response: Any) -> tuple[int, int]:
    usage = getattr(response, "usage", None)
    if usage is None:
        return 0, 0
    return int(getattr(usage, "input_tokens", 0) or 0), int(getattr(usage, "output_tokens", 0) or 0)


def _call(step: str, session_id: str | None, send: Any, extract: Any) -> Any:
    started = time.monotonic()
    input_tokens = output_tokens = 0
    if not settings.ai_enabled:
        _record(step, session_id, started, 0, 0, "AI is switched off on this server.")
        raise AIUnavailableError()
    if limits.over_spend_cap():
        _record(step, session_id, started, 0, 0, "Daily demo budget reached.")
        raise AIUnavailableError(
            "The demo has reached today's AI limit. Everything else still works; AI is back tomorrow."
        )
    try:
        response = send()
        input_tokens, output_tokens = _usage(response)
        if response.stop_reason == "refusal":
            raise AIUnavailableError("The AI declined this request.")
        if response.stop_reason == "max_tokens":
            raise AIUnavailableError("The AI's answer was too long and got cut off.")
        result = extract(response)
    except AIUnavailableError as exc:
        _record(step, session_id, started, input_tokens, output_tokens, exc.message)
        raise
    except anthropic.AuthenticationError as exc:
        logger.error("Claude authentication failed: %s", exc)
        _record(step, session_id, started, 0, 0, "The API key was rejected.")
        raise AIUnavailableError() from exc
    except anthropic.RateLimitError as exc:
        _record(step, session_id, started, 0, 0, "Rate limit reached.")
        raise AIUnavailableError("The AI is busy right now. Please try again in a minute.") from exc
    except anthropic.APIStatusError as exc:
        logger.error("Claude API error %s: %s", exc.status_code, exc)
        _record(step, session_id, started, 0, 0, f"API error {exc.status_code}.")
        raise AIUnavailableError() from exc
    except anthropic.APIConnectionError as exc:
        _record(step, session_id, started, 0, 0, "Couldn't reach the AI service.")
        raise AIUnavailableError() from exc
    except Exception as exc:
        logger.exception("Unexpected AI failure in step %s", step)
        _record(step, session_id, started, input_tokens, output_tokens, "Unexpected response.")
        raise AIUnavailableError() from exc

    audit.record_call(
        step=step,
        session_id=session_id,
        latency_ms=(time.monotonic() - started) * 1000,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        success=True,
    )
    return result


def _record(
    step: str, session_id: str | None, started: float, input_tokens: int, output_tokens: int, error: str
) -> None:
    audit.record_call(
        step=step,
        session_id=session_id,
        latency_ms=(time.monotonic() - started) * 1000,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        success=False,
        error=error,
    )


def generate_structured(
    *,
    step: str,
    prompt: str,
    schema: type[T],
    system: str | None = None,
    session_id: str | None = None,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    effort: str | None = None,
) -> T:
    """Ask Claude for output matching ``schema``; returns a validated instance.
    ``effort`` defaults to the CLAUDE_EFFORT setting."""
    kwargs = _request(prompt, system, max_tokens, effort or settings.claude_effort)

    def extract(response: Any) -> T:
        parsed = response.parsed_output
        if parsed is None:
            raise AIUnavailableError("The AI returned an answer we couldn't read.")
        return parsed

    return _call(
        step,
        session_id,
        lambda: _get_client().messages.parse(output_format=schema, **kwargs),
        extract,
    )
