from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.ai import client as ai_client
from app.config import settings
from app.core import limits


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path, monkeypatch):
    """Every test gets its own sessions folder and audit database."""
    monkeypatch.setattr(settings, "data_dir", tmp_path / "data")
    # Demo limits and the spend cap are off unless a test switches them on.
    for name in ("limit_files_per_day", "limit_analyses_per_day", "limit_questions_per_day"):
        monkeypatch.setattr(settings, name, 0)
    monkeypatch.setattr(settings, "daily_spend_cap_usd", 0.0)
    limits.reset_spend_cache()
    yield tmp_path / "data"


@pytest.fixture
def api() -> TestClient:
    from app.main import create_app

    return TestClient(create_app())


class FakeMessages:
    """Stands in for ``anthropic.Anthropic().messages``."""

    def __init__(self) -> None:
        self.responses: list[Any] = []
        self.calls: list[dict[str, Any]] = []

    def queue(self, response: Any) -> None:
        self.responses.append(response)

    def _next(self, kwargs: dict[str, Any]) -> Any:
        self.calls.append(kwargs)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    def parse(self, **kwargs: Any) -> Any:
        return self._next(kwargs)

    def create(self, **kwargs: Any) -> Any:
        return self._next(kwargs)


def fake_response(
    *,
    text: str = "",
    parsed: Any = None,
    stop_reason: str = "end_turn",
    input_tokens: int = 100,
    output_tokens: int = 50,
) -> SimpleNamespace:
    return SimpleNamespace(
        content=[SimpleNamespace(type="text", text=text)],
        parsed_output=parsed,
        stop_reason=stop_reason,
        usage=SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens),
    )


@pytest.fixture
def fake_claude():
    messages = FakeMessages()
    ai_client.set_client(SimpleNamespace(messages=messages))
    yield messages
    ai_client.set_client(None)
