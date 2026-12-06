"""Settings that are fine on a laptop but not in a real deployment (TRUST_PROXY=true)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import DEFAULT_LIMITS_SALT, Settings, settings
from app.main import create_app


def test_api_docs_are_served_locally(monkeypatch):
    monkeypatch.setattr(settings, "api_docs", True)
    client = TestClient(create_app())
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200


def test_api_docs_are_hidden_when_switched_off(monkeypatch):
    monkeypatch.setattr(settings, "api_docs", False)
    client = TestClient(create_app())
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404
    assert client.get("/api/health").status_code == 200


def test_api_docs_default_off_behind_a_proxy(monkeypatch):
    monkeypatch.delenv("API_DOCS", raising=False)
    monkeypatch.setenv("TRUST_PROXY", "true")
    assert Settings().api_docs is False
    monkeypatch.setenv("API_DOCS", "true")
    assert Settings().api_docs is True
    monkeypatch.setenv("TRUST_PROXY", "false")
    monkeypatch.delenv("API_DOCS")
    assert Settings().api_docs is True


def test_a_deployment_refuses_the_public_salt(monkeypatch):
    monkeypatch.setattr(settings, "trust_proxy", True)
    monkeypatch.setattr(settings, "limits_salt", DEFAULT_LIMITS_SALT)
    with pytest.raises(RuntimeError, match="LIMITS_SALT"):
        create_app()
    monkeypatch.setattr(settings, "limits_salt", "3f9c1a7be04d4c2e")
    assert TestClient(create_app()).get("/api/health").status_code == 200


def test_an_empty_salt_counts_as_unset(monkeypatch):
    monkeypatch.setenv("LIMITS_SALT", "")
    assert Settings().limits_salt == DEFAULT_LIMITS_SALT
