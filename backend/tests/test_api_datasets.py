from __future__ import annotations

import pytest

from app.config import settings
from app.core.samples import SAMPLES


def test_health(api):
    response = api.get("/api/health")
    assert response.status_code == 200
    assert response.json()["model"] == "claude-haiku-5-5"


def test_upload_csv(api):
    response = api.post(
        "/api/datasets", files={"file": ("sales.csv", b"city,sales\nPune,10\nDelhi,20\n", "text/csv")}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["rows"] == 2 and body["columns"] == 2
    assert api.get(f"/api/datasets/{body['session_id']}").json()["filename"] == "sales.csv"


def test_upload_rejects_binary_with_plain_message(api):
    response = api.post("/api/datasets", files={"file": ("x.csv", b"\x00\x00\x00", "text/csv")})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "file_rejected"


def test_upload_rejects_oversize(api, monkeypatch):
    monkeypatch.setattr(settings, "max_upload_bytes", 5)
    response = api.post("/api/datasets", files={"file": ("x.csv", b"a,b\n1,2\n", "text/csv")})
    assert response.status_code == 400
    assert "larger than" in response.json()["error"]["message"]


def test_unknown_session_is_plain_404(api):
    response = api.get("/api/datasets/" + "0" * 32)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "session_expired"


def test_lists_samples(api):
    ids = {s["id"] for s in api.get("/api/samples").json()}
    assert ids == set(SAMPLES)


@pytest.mark.parametrize("sample_id", list(SAMPLES))
def test_every_sample_loads(api, sample_id):
    response = api.post(f"/api/datasets/samples/{sample_id}")
    assert response.status_code == 200, response.text
    assert response.json()["rows"] > 500


def test_unknown_sample(api):
    assert api.post("/api/datasets/samples/nope").status_code == 404


def test_cors_allows_only_configured_origins(api):
    ok = api.options(
        "/api/health",
        headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET"},
    )
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"
    bad = api.options(
        "/api/health",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in bad.headers


def test_usage_endpoints_only_show_one_session(api):
    sid = api.post("/api/datasets/samples/retail_sales").json()["session_id"]
    assert api.get("/api/usage", params={"session_id": sid}).json()["calls"] == 0
    assert api.get("/api/audit", params={"session_id": sid, "failures_only": True}).json() == []
    # Without a session, or with one that doesn't exist, nothing is listed: the audit log holds every
    # visitor's session ids, and a session id is the key to that visitor's data.
    assert api.get("/api/audit").status_code == 422
    assert api.get("/api/usage").status_code == 422
    assert api.get("/api/audit", params={"session_id": "0" * 32}).status_code == 404
