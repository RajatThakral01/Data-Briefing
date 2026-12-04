"""Save real API responses for one sample as frontend fixtures.

Runs the whole flow through the API in-process with real Claude (about half a
cent) and writes ``frontend/lib/fixtures/<sample>.json`` for the style guide's
mock report. From the backend folder:

    python -m scripts.export_fixtures [sample_id] [question ...]
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import settings
from app.main import create_app

OUT = Path(__file__).resolve().parents[2] / "frontend" / "lib" / "fixtures"
DEFAULT_QUESTIONS = ["Which city has the highest revenue?", "How has revenue changed month by month in 2025?"]


def _ok(response):
    if response.status_code >= 400:
        raise SystemExit(f"{response.request.url}: {response.status_code} {response.text[:300]}")
    return response.json()


def main(sample_id: str, questions: list[str]) -> None:
    with tempfile.TemporaryDirectory() as folder:
        settings.data_dir = Path(folder)
        api = TestClient(create_app())
        dataset = _ok(api.post(f"/api/datasets/samples/{sample_id}"))
        sid = dataset["session_id"]
        _ok(api.post(f"/api/datasets/{sid}/analysis"))
        deadline = time.time() + 180
        while time.time() < deadline:
            status = _ok(api.get(f"/api/datasets/{sid}/analysis/status"))
            if status["state"] in ("done", "error"):
                break
            time.sleep(0.5)
        if status["state"] != "done":
            raise SystemExit(f"analysis did not finish: {status}")

        answers = []
        for question in questions:
            answers.append(_ok(api.post(f"/api/datasets/{sid}/ask", json={"question": question})))

        fixture = {
            "dataset": _ok(api.get(f"/api/datasets/{sid}")),
            "profile": _ok(api.get(f"/api/datasets/{sid}/profile")),
            "cleaning": _ok(api.get(f"/api/datasets/{sid}/cleaning")),
            "analysis": _ok(api.get(f"/api/datasets/{sid}/analysis")),
            "suggestions": _ok(api.get(f"/api/datasets/{sid}/ask/suggestions"))["suggestions"],
            "answers": answers,
            "usage": _ok(api.get("/api/usage")),
        }
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{sample_id}.json"
    path.write_text(json.dumps(fixture, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote {path} ({path.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    args = sys.argv[1:]
    main(args[0] if args else "retail_sales", args[1:] or DEFAULT_QUESTIONS)
