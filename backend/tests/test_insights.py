from __future__ import annotations

import re

import numpy as np
import pandas as pd
import pytest

from app.ai import client as ai
from app.core.files import load_table
from app.core.samples import SAMPLES, read_sample_bytes
from app.insights import briefing as b
from app.insights import detectors as d
from app.insights.engine import run_analysis
from app.insights.metrics import Metric, by_group, evaluate, format_value
from app.insights.models import Fact, FindingKind
from app.insights.playbooks import build_setup
from app.pipeline import cleaning
from app.pipeline.column_intelligence import rule_profile
from app.pipeline.models import Role
from app.pipeline.profiler import profile_frame
from tests.conftest import fake_response

_CACHE: dict = {}


def _no_ai(**_kwargs):
    raise ai.AIUnavailableError()


def prepared(sample_id: str, edit=None):
    """Cleaned sample with a rules profile; no Claude calls."""
    key = (sample_id, edit)
    if key not in _CACHE:
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(ai, "generate_structured", _no_ai)
            sample = SAMPLES[sample_id]
            raw = load_table(read_sample_bytes(sample))
            profile = rule_profile(profile_frame(raw), sample.filename)
            if edit:
                profile = edit(profile)
            plan = cleaning.build_plan(raw, profile)
            df = cleaning.replay(raw, plan)
            _CACHE[key] = (df, profile, plan, run_analysis(df, profile, plan))
    return _CACHE[key]


def _find(analysis, kind, **evidence_or_fields):
    out = []
    for f in analysis.findings:
        if f.kind != kind:
            continue
        if all(getattr(f, k, None) == v or f.evidence.get(k) == v for k, v in evidence_or_fields.items()):
            out.append(f)
    return out


# ── Metrics ──────────────────────────────────────────────────────────────────


def test_metric_kinds():
    df = pd.DataFrame(
        {
            "g": ["a"] * 10 + ["b"] * 10 + ["c"] * 3,
            "amount": [10.0] * 10 + [20.0] * 10 + [None] * 3,
            "left": ["Yes"] * 5 + ["No"] * 15 + [None] * 3,
            "spend": [5.0] * 23,
        }
    )
    total = Metric(key="amount", label="Amount", kind="sum", format="money", column="amount", unit="$")
    avg = Metric(key="avg", label="Avg", kind="average", format="number", column="amount")
    rate = Metric(key="left", label="Left", kind="rate", format="rate", column="left", positive="Yes")
    ratio = Metric(key="r", label="R", kind="ratio", format="ratio", numerator="amount", denominator="spend")
    assert evaluate(df, total) == 300
    assert evaluate(df, avg) == 15
    assert evaluate(df, rate) == 0.25  # blanks are not counted
    assert evaluate(df, ratio) == pytest.approx(300 / 115)
    groups = by_group(df, rate, "g")
    assert list(groups["g"]) == ["a", "b"]  # "c" has fewer than 10 rows
    assert list(groups["value"]) == [0.5, 0.0]


@pytest.mark.parametrize(
    ("value", "fmt", "unit", "shown"),
    [
        (38_300_000, "money", "₹", "₹3.83 Cr"),
        (707_000, "money", "₹", "₹7.07 L"),
        (2_160_000, "money", "$", "$2.16M"),
        (25_800, "money", "$", "$25.8K"),
        (97.16, "money", "$", "$97.16"),
        (0, "money", "$", "$0"),
        (0.236, "rate", None, "23.6%"),
        (9.66, "ratio", None, "9.7×"),
        (23.9, "number", "months", "23.9 months"),
        (6200, "count", None, "6,200"),
    ],
)
def test_format_value(value, fmt, unit, shown):
    assert format_value(value, fmt, unit) == shown


# ── Planted findings ─────────────────────────────────────────────────────────


def test_retail_planted_patterns():
    df, _, _, analysis = prepared("retail_sales")
    season = _find(analysis, FindingKind.seasonality)[0]
    assert season.facts["month"].display == "November"
    assert season.facts["uplift_last"].value < season.facts["uplift_prev"].value  # weaker in 2025
    dip = [f for f in _find(analysis, FindingKind.anomaly) if f.facts["when"].display == "March 2025"]
    assert dip and dip[0].facts["usual"].value > dip[0].facts["value"].value
    trend = _find(analysis, FindingKind.trend, metric="discount_share")[0]
    assert trend.facts["end"].value > trend.facts["start"].value + 0.15
    risk = _find(analysis, FindingKind.risk_group)[0]
    assert risk.segment == "Fashion + Marketplace"
    mumbai = _find(analysis, FindingKind.segment_gap, metric="avg_value", dimension="City")[0]
    assert mumbai.segment == "Mumbai"
    # KPI tiles compare December 2025 with December 2024, not with the November peak.
    kpis = analysis.findings[0]
    assert "December 2024" in kpis.facts["kpi1_change"].label
    assert kpis.facts["kpi1_change"].display.startswith("up")


def test_saas_contract_churn_and_drivers():
    _, _, _, analysis = prepared("saas_churn")
    gap = _find(analysis, FindingKind.segment_gap, dimension="Contract", metric="Churned")[0]
    assert gap.facts["value"].display == "23.6%" and gap.facts["other"].display == "5.0%"
    assert int(gap.id[1:]) <= 3
    assert "Contract" in [driver.feature for driver in analysis.drivers.drivers]
    assert analysis.drivers.model_score >= 0.65
    # Signup dates describe customers, not a timeline: no time-based findings.
    assert analysis.period is None
    assert not _find(analysis, FindingKind.trend) and not _find(analysis, FindingKind.anomaly)


def test_marketing_return_on_spend_and_meta_week():
    _, _, _, analysis = prepared("marketing_campaigns")
    ranking = _find(analysis, FindingKind.segment_gap, metric="return_on_spend", dimension="Channel")[0]
    assert ranking.facts["best_name"].display == "Email"
    assert ranking.facts["worst_name"].display == "Influencer"
    assert analysis.findings[1].id == "f1" and analysis.findings[1].metric == "return_on_spend"
    meta = [f for f in _find(analysis, FindingKind.anomaly) if f.segment == "Meta Ads"][0]
    assert meta.facts["when"].display == "the week of 11 Aug 2025"
    assert meta.facts["partner_value"].display == "$0"


def _overtime_is_a_metric(profile):
    """Claude labels "Overtime" a yes/no metric rather than a grouping column."""
    columns = [
        c.model_copy(update={"role": Role.metric}) if c.name == "Overtime" else c for c in profile.columns
    ]
    return profile.model_copy(update={"columns": columns})


@pytest.mark.parametrize("edit", [None, _overtime_is_a_metric])
def test_hr_overtime_attrition(edit):
    df, _, _, analysis = prepared("hr_attrition", edit)
    gaps = _find(analysis, FindingKind.segment_gap, dimension="Overtime", metric="Attrition")
    drivers = [driver.feature for driver in analysis.drivers.drivers]
    assert "Overtime" in drivers and "Satisfaction (1-5)" in drivers
    overtime = next(driver for driver in analysis.drivers.drivers if driver.feature == "Overtime")
    assert round(overtime.high_value * 100, 1) == 28.9 and round(overtime.low_value * 100, 1) == 6.8
    if gaps:
        assert gaps[0].facts["value"].display == "28.9%"


def test_hr_findings_never_show_personal_values():
    df, _, _, analysis = prepared("hr_attrition")
    text = analysis.model_dump_json()
    for column in ["Full Name", "Work Email", "Mobile Number", "PAN Number"]:
        for value in df[column].dropna().astype(str).unique():
            assert value not in text, f"{column} leaked"
    salary = df["Monthly Salary (INR)"]
    assert f"{int(salary.iloc[0]):,}" not in text or salary.iloc[0] in (
        salary.quantile([0, 0.25, 0.5, 0.75, 1])
    )


def test_noise_has_no_findings():
    rng = np.random.default_rng(1)
    n = 3000
    df = pd.DataFrame(
        {
            "Order Date": pd.date_range("2024-01-01", periods=730, freq="D").repeat(5)[:n],
            "Region": pd.array(rng.choice(["North", "South", "East", "West"], n), dtype="string"),
            "Channel": pd.array(rng.choice(["Web", "Store", "App"], n), dtype="string"),
            "Revenue": rng.normal(1000, 100, n).round(2),
            "Returned": pd.array(rng.choice(["Yes", "No"], n, p=[0.1, 0.9]), dtype="string"),
        }
    )
    profile = rule_profile(profile_frame(df), "orders.csv")
    setup = build_setup(df, profile)
    tl = d.timeline(df, setup)
    assert not d.segment_gaps(df, setup)
    assert not d.anomalies(df, setup, tl)
    assert not d.trend(df, setup, tl)
    assert not d.risk_groups(df, setup)
    assert not d.seasonality(df, setup, tl)


# ── Briefing: numbers can't be wrong ─────────────────────────────────────────


def _briefing_input(sample_id="saas_churn"):
    _, profile, plan, analysis = prepared(sample_id)
    df = prepared(sample_id)[0]
    setup = build_setup(df, profile, plan)
    return setup, analysis.findings[0], analysis.findings[1:], len(df)


def _good_answer(findings):
    first = next(f for f in findings if "other" in f.facts)  # the Monthly vs Annual contract gap
    return b.AIBriefing(
        headline="Monthly contracts are where most customers leave.",
        summary="Churn is {f0.kpi1} overall across {f0.kpi2} accounts.",
        sections=[
            b.AISection(
                finding_id=first.id,
                headline="Monthly contracts churn far more",
                story="Monthly customers churn at {" + first.id + ".value} against {" + first.id + ".other}.",
                action="Offer monthly customers an annual plan.",
            )
        ],
    )


def test_verifier_accepts_placeholders_and_names_with_digits():
    setup, kpis, findings, rows = _briefing_input()
    facts = b.fact_table([kpis, *findings])
    corpus = b._allowed_corpus(setup, findings)
    answer = _good_answer(findings)
    answer.sections[0].story += " Support Tickets (90d) are also worth a look."
    assert b.verify(answer, facts, corpus, {f.id for f in findings}) == []


@pytest.mark.parametrize(
    ("field", "text", "message"),
    [
        ("summary", "Churn is 14.5% overall.", "typed directly"),
        ("summary", "Churn is {f9.nope} overall.", "not one of the given placeholders"),
        ("headline", "About 3 in 10 monthly customers leave.", "typed directly"),
    ],
)
def test_verifier_rejects_typed_numbers(field, text, message):
    setup, kpis, findings, rows = _briefing_input()
    answer = _good_answer(findings)
    setattr(answer, field, text)
    ids = {f.id for f in findings}
    errors = b.verify(answer, b.fact_table([kpis, *findings]), b._allowed_corpus(setup, findings), ids)
    assert any(message in e for e in errors)


def test_briefing_retries_then_renders_numbers(fake_claude):
    setup, kpis, findings, rows = _briefing_input()
    bad = _good_answer(findings).model_copy(update={"summary": "Churn is 14.5%."})
    fake_claude.queue(fake_response(parsed=bad))
    fake_claude.queue(fake_response(parsed=_good_answer(findings)))
    result = b.write_briefing(setup, kpis, findings, rows, session_id="t")
    assert result.generated_by == "ai"
    assert result.summary == "Churn is 14.5% overall across 2,400 accounts."
    assert "{" not in result.sections[0].story and "23.6%" in result.sections[0].story
    assert "typed directly" in fake_claude.calls[1]["messages"][0]["content"]


def test_briefing_falls_back_to_template(fake_claude):
    setup, kpis, findings, rows = _briefing_input()
    bad = _good_answer(findings).model_copy(update={"summary": "Churn is 14.5%."})
    fake_claude.queue(fake_response(parsed=bad))
    fake_claude.queue(fake_response(parsed=bad))
    result = b.write_briefing(setup, kpis, findings, rows)
    assert result.generated_by == "template"
    assert result.sections and result.headline


def test_briefing_prompt_has_no_personal_values(fake_claude):
    df = prepared("hr_attrition")[0]
    setup, kpis, findings, rows = _briefing_input("hr_attrition")
    fake_claude.queue(fake_response(stop_reason="refusal"))
    b.write_briefing(setup, kpis, findings, rows)
    prompt = fake_claude.calls[0]["messages"][0]["content"]
    for column in ["Full Name", "Work Email", "Mobile Number", "PAN Number"]:
        for value in df[column].dropna().astype(str).unique():
            assert value not in prompt
    assert "{f1." in prompt  # numbers are given as placeholders


@pytest.mark.parametrize("sample_id", list(SAMPLES))
def test_every_number_in_the_template_briefing_is_a_fact(sample_id):
    df, profile, plan, analysis = prepared(sample_id)
    setup = build_setup(df, profile, plan)
    known = {
        token.strip(b._STRIP).lower()
        for finding in analysis.findings
        for fact in finding.facts.values()
        for token in fact.display.split()
    }
    known |= b._allowed_corpus(setup, analysis.findings)
    briefing = analysis.briefing
    texts = [briefing.headline, briefing.summary]
    texts += [part for s in briefing.sections for part in (s.headline, s.story, s.action)]
    for text in texts:
        for token in re.findall(r"\S*\d\S*", text):
            assert token.strip(b._STRIP).lower() in known, f"{token!r} in: {text}"


@pytest.mark.parametrize("sample_id", list(SAMPLES))
def test_analysis_shape(sample_id):
    _, _, _, analysis = prepared(sample_id)
    assert analysis.findings[0].id == "f0" and analysis.findings[0].kind == FindingKind.kpi
    assert [f.id for f in analysis.findings] == [f"f{i}" for i in range(len(analysis.findings))]
    assert len(analysis.dashboard.kpis) == 4
    assert 1 <= len(analysis.dashboard.charts) <= 8
    assert analysis.briefing.generated_by == "template"
    assert 1 <= len(analysis.briefing.sections) <= 6
    assert analysis.timings["total"] < 10


def test_briefing_verifier_rejects_unknown_placeholders():
    facts = {"f1.value": Fact(id="f1.value", value=0.1, display="10.0%", format="rate")}
    good = b.AIBriefing(
        headline="Up {f1.value}",
        summary="Fine.",
        sections=[b.AISection(finding_id="f1", headline="h", story="s", action="a")],
    )
    assert b.verify(good, facts, set(), {"f1"}) == []
    bad = good.model_copy(update={"summary": "Across orders from {dataset.period}, revenue rose."})
    assert any("placeholder" in e for e in b.verify(bad, facts, set(), {"f1"}))


def test_render_keeps_one_direction_word():
    facts = {
        "f1.change": Fact(id="f1.change", display="up 27.9%"),
        "f2.change": Fact(id="f2.change", display="down 7.3%"),
    }
    text = "Orders are up {f1.change}, and order value fell {f2.change}; revenue grew by {f1.change}."
    assert b.render(text, facts) == "Orders are up 27.9%, and order value fell 7.3%; revenue grew by 27.9%."
    # Without a verb in front the display stands as written.
    assert b.render("Orders: {f1.change}.", facts) == "Orders: up 27.9%."


def test_rate_from_a_past_participle_column_reads_as_a_noun():
    df, profile, plan, _ = prepared("retail_sales")
    setup = build_setup(df, profile, plan)
    titles = [m.title for m in setup.metrics]
    assert "Return rate" in titles
    assert "Returned rate" not in titles


def test_cost_per_label_reads_naturally():
    from app.insights.playbooks import _per_noun

    assert _per_noun("Conversions") == "conversion"
    assert _per_noun("Signups") == "signup"
    assert _per_noun("Sales made") == "conversion"  # not "Cost per sales made"


def test_render_drops_a_noun_repeated_after_the_row_count():
    """Found with real Claude: the row count already reads "4,369 orders", and Claude wrote
    "{f0.rows} wholesale orders", giving "4,369 orders wholesale orders"."""
    facts = {"f0.rows": Fact(id="f0.rows", display="4,369 orders")}
    assert b.render("This file covers {f0.rows} wholesale orders.", facts) == (
        "This file covers 4,369 wholesale orders."
    )
    assert b.render("It holds {f0.rows} orders.", facts) == "It holds 4,369 orders."
    assert b.render("Across {f0.rows} from 2024.", facts) == "Across 4,369 orders from 2024."
    # Different nouns are left alone.
    assert b.render("{f0.rows} came from repeat customers.", facts) == (
        "4,369 orders came from repeat customers."
    )
    # Found with real Claude on an HR file: "810 employees employee records".
    people = {"f0.rows": Fact(id="f0.rows", display="810 employees")}
    assert b.render("Across {f0.rows} employee records, most stayed.", people) == (
        "Across 810 employee records, most stayed."
    )
    assert b.render("Across {f0.rows} in five teams.", people) == "Across 810 employees in five teams."
    assert b.render("Of {f0.rows} employees, most stayed.", people) == "Of 810 employees, most stayed."
