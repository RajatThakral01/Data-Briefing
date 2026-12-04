from __future__ import annotations

import pytest

from app.core.files import load_table
from app.core.samples import SAMPLES, read_sample_bytes
from app.insights.filtered import filter_options, filtered_dashboard
from app.pipeline.cleaning import AIMergeSuggestions
from tests.conftest import fake_response
from tests.test_column_intelligence import understanding_from_rules
from tests.test_insights import prepared


def test_filter_options_list_public_groupings_and_dates():
    df, profile, plan, _ = prepared("hr_attrition")
    options = filter_options(df, profile, plan)
    names = [c["name"] for c in options["columns"]]
    assert 1 <= len(names) <= 3
    assert not {"Full Name", "Work Email", "Monthly Salary (INR)"} & set(names)
    assert all(c["values"] for c in options["columns"])


def test_filtered_dashboard_matches_pandas():
    df, profile, plan, _ = prepared("retail_sales")
    out = filtered_dashboard(
        df, profile, plan, {"Category": ["Electronics"]}, start="2025-01-01", end="2025-12-31"
    )
    part = df[(df["Category"] == "Electronics") & (df["Order Date"].dt.year == 2025)]
    assert out["rows"] == len(part)
    revenue = next(k for k in out["kpis"] if k["title"] == "Revenue")
    assert revenue["reference"]["value"] == pytest.approx(part["Revenue"].sum(), rel=1e-6)
    titles = [c["title"] for c in out["charts"]]
    assert not any(
        "product category" in t.lower() and t.startswith("Revenue by") for t in titles
    )  # one value left
    assert out["charts"] and len(out["charts"]) <= 6


def test_too_few_rows_gives_a_message():
    df, profile, plan, _ = prepared("retail_sales")
    out = filtered_dashboard(df, profile, plan, {"City": ["Unknown"]}, start="2025-12-30", end="2025-12-31")
    assert out["charts"] == [] and "too few" in out["message"]


def test_unknown_filter_columns_are_ignored():
    df, profile, plan, _ = prepared("hr_attrition")
    out = filtered_dashboard(df, profile, plan, {"Monthly Salary (INR)": ["75900"]})
    assert out["rows"] == len(df)


def test_dashboard_api(api, fake_claude):
    sid = api.post("/api/datasets/samples/retail_sales").json()["session_id"]
    raw = load_table(read_sample_bytes(SAMPLES["retail_sales"]))
    fake_claude.queue(fake_response(parsed=understanding_from_rules(raw)))
    fake_claude.queue(fake_response(parsed=AIMergeSuggestions(groups=[])))
    options = api.get(f"/api/datasets/{sid}/dashboard/filters").json()
    assert options["time"]["start"] < options["time"]["end"]
    column = options["columns"][0]
    body = {"filters": {column["name"]: column["values"][:1]}}
    out = api.post(f"/api/datasets/{sid}/dashboard", json=body).json()
    assert 0 < out["rows"] < out["total_rows"]
    assert api.post(f"/api/datasets/{sid}/dashboard", json={"start": "not a date"}).status_code == 422
