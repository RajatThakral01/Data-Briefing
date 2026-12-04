from __future__ import annotations

import io

import pandas as pd

from app.core import sessions
from app.core.files import load_table
from app.core.samples import SAMPLES, read_sample_bytes
from app.pipeline import artefacts
from app.pipeline.cleaning import AIMergeGroup, AIMergeSuggestions
from tests.conftest import fake_response
from tests.test_column_intelligence import understanding_from_rules


def _start(api, fake_claude, sample_id: str) -> str:
    sid = api.post(f"/api/datasets/samples/{sample_id}").json()["session_id"]
    df = load_table(read_sample_bytes(SAMPLES[sample_id]))
    fake_claude.queue(fake_response(parsed=understanding_from_rules(df)))
    return sid


def _retail(api, fake_claude) -> str:
    sid = _start(api, fake_claude, "retail_sales")
    merges = AIMergeSuggestions(
        groups=[
            AIMergeGroup(column="City", canonical="Mumbai", variants=["Bombay"]),
            AIMergeGroup(column="City", canonical="Bengaluru", variants=["Bangalore"]),
        ]
    )
    fake_claude.queue(fake_response(parsed=merges))
    return sid


def test_cleaning_flow(api, fake_claude):
    sid = _retail(api, fake_claude)
    assert api.get(f"/api/datasets/{sid}/cleaning").status_code == 404

    body = api.post(f"/api/datasets/{sid}/cleaning").json()
    assert len(fake_claude.calls) == 2  # profile + merge suggestions, nothing else
    assert body["merges_by"] == "ai"
    assert body["rows_before"] == 6237 and body["rows_after"] == 6200
    assert body["open_questions"] >= 2
    assert api.post(f"/api/datasets/{sid}/cleaning").json() == body  # cached
    assert len(fake_claude.calls) == 2

    # Accept a merge.
    sessions.save_json(sid, artefacts.ANALYSIS, {"stale": True})
    merged = api.patch(f"/api/datasets/{sid}/cleaning/merge_values:City:Mumbai", json={"applied": True})
    assert merged.status_code == 200
    assert sessions.load_json(sid, artefacts.ANALYSIS) is None  # analysis must be redone
    clean = sessions.load_frame(sid, artefacts.CLEAN_FRAME)
    assert "Bombay" not in set(clean["City"].dropna())

    # Undo duplicates removal.
    undone = api.patch(f"/api/datasets/{sid}/cleaning/remove_duplicates", json={"applied": False}).json()
    assert undone["rows_after"] == 6237
    assert api.get(f"/api/datasets/{sid}/cleaning").json() == undone


def test_unknown_fix_and_bad_body(api, fake_claude):
    sid = _retail(api, fake_claude)
    api.post(f"/api/datasets/{sid}/cleaning")
    missing = api.patch(f"/api/datasets/{sid}/cleaning/nope", json={"applied": True})
    assert missing.status_code == 404
    assert api.patch(f"/api/datasets/{sid}/cleaning/remove_duplicates", json={}).status_code == 422


def test_cleaning_works_without_claude(api, fake_claude):
    sid = api.post("/api/datasets/samples/retail_sales").json()["session_id"]
    fake_claude.queue(fake_response(stop_reason="refusal"))  # profile
    fake_claude.queue(fake_response(stop_reason="refusal"))  # merges
    body = api.post(f"/api/datasets/{sid}/cleaning").json()
    assert body["merges_by"] == "rules"
    assert any(f["kind"] == "merge_values" for f in body["fixes"])


def test_profile_edit_rebuilds_cleaning(api, fake_claude):
    sid = _retail(api, fake_claude)
    api.post(f"/api/datasets/{sid}/cleaning")
    api.patch(f"/api/datasets/{sid}/columns/City", json={"label": "Town"})
    assert api.get(f"/api/datasets/{sid}/cleaning").status_code == 404
    fake_claude.queue(fake_response(parsed=AIMergeSuggestions(groups=[])))
    body = api.post(f"/api/datasets/{sid}/cleaning").json()
    assert any("‘Town’" in f["done_text"] for f in body["fixes"])


def test_profile_edit_keeps_the_users_fix_decisions(api, fake_claude):
    sid = _retail(api, fake_claude)
    api.post(f"/api/datasets/{sid}/cleaning")
    api.patch(f"/api/datasets/{sid}/cleaning/merge_values:City:Mumbai", json={"applied": True})
    api.patch(f"/api/datasets/{sid}/cleaning/remove_duplicates", json={"applied": False})

    api.patch(f"/api/datasets/{sid}/columns/Channel", json={"label": "Sales channel"})
    fake_claude.queue(fake_response(parsed=AIMergeSuggestions(groups=[
        AIMergeGroup(column="City", canonical="Mumbai", variants=["Bombay"]),
    ])))  # fmt: skip
    plan = api.post(f"/api/datasets/{sid}/cleaning").json()
    applied = {f["id"]: f["applied"] for f in plan["fixes"]}
    assert applied["merge_values:City:Mumbai"] is True
    assert applied["remove_duplicates"] is False


def test_export_is_masked_by_default(api, fake_claude):
    sid = _start(api, fake_claude, "hr_attrition")
    fake_claude.queue(fake_response(parsed=AIMergeSuggestions(groups=[])))
    response = api.get(f"/api/datasets/{sid}/export/cleaned.csv")
    assert response.status_code == 200
    assert 'filename="hr_attrition-cleaned.csv"' in response.headers["content-disposition"]
    exported = pd.read_csv(io.StringIO(response.content.decode("utf-8-sig")))
    raw = load_table(read_sample_bytes(SAMPLES["hr_attrition"]))
    assert len(exported) == len(raw) - 6
    emails = set(raw["Work Email"].dropna())
    assert not emails & set(exported["Work Email"].dropna())

    unmasked = api.get(f"/api/datasets/{sid}/export/cleaned.csv?unmasked=true")
    full = pd.read_csv(io.StringIO(unmasked.content.decode("utf-8-sig")))
    assert set(full["Work Email"].dropna()) <= emails


def test_change_log_export(api, fake_claude):
    sid = _retail(api, fake_claude)
    text = api.get(f"/api/datasets/{sid}/export/changes.txt").text
    assert "Removed 37 repeated" in text


def test_quick_decisions_on_two_fixes_both_stick(api, fake_claude):
    """Two clicks at once must not both load the same plan and have the last save win."""
    from concurrent.futures import ThreadPoolExecutor

    sid = _retail(api, fake_claude)
    api.post(f"/api/datasets/{sid}/cleaning")
    fixes = ["merge_values:City:Mumbai", "merge_values:City:Bengaluru"]
    with ThreadPoolExecutor(2) as pool:
        list(
            pool.map(lambda f: api.patch(f"/api/datasets/{sid}/cleaning/{f}", json={"applied": True}), fixes)
        )
    plan = api.get(f"/api/datasets/{sid}/cleaning").json()
    applied = {f["id"] for f in plan["fixes"] if f["applied"]}
    assert set(fixes) <= applied
