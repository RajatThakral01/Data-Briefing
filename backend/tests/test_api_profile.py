from __future__ import annotations

from app.core import sessions
from app.core.files import load_table
from app.core.samples import SAMPLES, read_sample_bytes
from app.pipeline import artefacts
from tests.conftest import fake_response
from tests.test_column_intelligence import understanding_from_rules


def _load(api, sample_id="hr_attrition") -> str:
    return api.post(f"/api/datasets/samples/{sample_id}").json()["session_id"]


def _queue_profile(fake_claude, sample_id="hr_attrition"):
    df = load_table(read_sample_bytes(SAMPLES[sample_id]))
    fake_claude.queue(fake_response(parsed=understanding_from_rules(df)))


def test_profile_is_built_once_and_cached(api, fake_claude):
    sid = _load(api)
    assert api.get(f"/api/datasets/{sid}/profile").status_code == 404
    _queue_profile(fake_claude)
    first = api.post(f"/api/datasets/{sid}/profile").json()
    second = api.post(f"/api/datasets/{sid}/profile").json()
    assert first == second
    assert len(fake_claude.calls) == 1
    assert first["main_metric"] == "Attrition"
    assert api.get(f"/api/datasets/{sid}/profile").json()["title"] == "Test data"


def test_profile_falls_back_when_ai_is_down(api, fake_claude):
    sid = _load(api)
    fake_claude.queue(fake_response(stop_reason="refusal"))
    body = api.post(f"/api/datasets/{sid}/profile").json()
    assert body["generated_by"] == "rules"


def test_edit_column_and_invalidate_downstream(api, fake_claude):
    sid = _load(api)
    _queue_profile(fake_claude)
    api.post(f"/api/datasets/{sid}/profile")
    sessions.save_json(sid, artefacts.ANALYSIS, {"stale": True})

    response = api.patch(f"/api/datasets/{sid}/columns/Department", json={"label": "Team"})
    assert response.status_code == 200
    team = next(c for c in response.json()["columns"] if c["name"] == "Department")
    assert team["label"] == "Team" and team["user_edited"] == ["label"]
    assert sessions.load_json(sid, artefacts.ANALYSIS) is None


def test_bad_edits_get_plain_errors(api, fake_claude):
    sid = _load(api)
    _queue_profile(fake_claude)
    api.post(f"/api/datasets/{sid}/profile")
    bad = api.patch(f"/api/datasets/{sid}/columns/Department", json={"role": "metric"})
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "invalid_edit"
    unknown_field = api.patch(f"/api/datasets/{sid}/columns/Department", json={"colour": "red"})
    assert unknown_field.status_code == 422


def test_preview_masks_private_columns_even_before_profiling(api):
    sid = _load(api)
    body = api.get(f"/api/datasets/{sid}/preview", params={"limit": 5}).json()
    assert len(body["rows"]) == 5
    assert {"Full Name", "Work Email", "PAN Number", "Monthly Salary (INR)"} <= set(body["masked_columns"])
    row = body["rows"][0]
    assert "@" not in row["Full Name"]
    assert row["Work Email"].startswith(row["Work Email"][0] + "***@")
    assert row["Monthly Salary (INR)"] == "•" * 4
    assert row["Department"]  # public columns untouched
