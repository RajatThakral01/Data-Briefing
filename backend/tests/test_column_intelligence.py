from __future__ import annotations

import pandas as pd
import pytest

from app.ai.client import AIUnavailableError
from app.core.files import load_table
from app.core.samples import SAMPLES, read_sample_bytes
from app.pipeline import column_intelligence as ci
from app.pipeline.models import (
    Aggregation,
    AIColumnLabel,
    AIDatasetUnderstanding,
    Domain,
    Role,
    SemanticType,
    Sensitivity,
)
from app.pipeline.profiler import profile_frame
from tests.conftest import fake_response
from tests.golden.profiles import score


def _sample(sample_id: str) -> pd.DataFrame:
    return load_table(read_sample_bytes(SAMPLES[sample_id]))


def understanding_from_rules(df: pd.DataFrame, **overrides) -> AIDatasetUnderstanding:
    """A plausible Claude answer, built from the rules, with per-column overrides."""
    profile = ci.rule_profile(profile_frame(df), "data.csv")
    columns = []
    for c in profile.columns:
        fields = {
            "name": c.name,
            "label": c.label,
            "description": c.description,
            "semantic_type": c.semantic_type,
            "role": c.role,
            "sensitivity": c.sensitivity,
            "aggregation": c.aggregation,
            "unit": c.unit,
            "synonyms": ["alias"],
        }
        fields.update(overrides.get(c.name, {}))
        columns.append(AIColumnLabel(**fields))
    return AIDatasetUnderstanding(
        domain=profile.domain,
        title="Test data",
        summary="Test summary.",
        row_meaning="Each row is one thing.",
        main_metric=profile.main_metric,
        columns=columns,
    )


@pytest.mark.parametrize("sample_id", list(SAMPLES))
def test_rules_alone_meet_the_accuracy_bar(sample_id):
    profile = ci.rule_profile(profile_frame(_sample(sample_id)), f"{sample_id}.csv")
    result = score(sample_id, profile)
    assert result["accuracy"] >= 0.9, result["wrong"]
    assert result["privacy_misses"] == []
    assert result["main_ok"], profile.main_metric


def test_merge_rejects_impossible_ai_answers():
    df = pd.DataFrame(
        {
            "City": pd.array(["Pune", "Delhi"] * 20, dtype="string"),
            "Sales": [10.0, 20.0] * 20,
            "Email": pd.array([f"p{i}@x.example" for i in range(40)], dtype="string"),
        }
    )
    facts = profile_frame(df)
    answer = understanding_from_rules(
        df,
        City={"semantic_type": SemanticType.money, "role": Role.metric, "aggregation": Aggregation.sum},
        Sales={"aggregation": Aggregation.rate},
        Email={"sensitivity": Sensitivity.public, "role": Role.metric},
    )
    profile = ci.merge(facts, answer)
    city, sales, email = profile.columns
    assert (city.semantic_type, city.role) == (SemanticType.location, Role.dimension)
    assert sales.aggregation == Aggregation.sum
    assert email.sensitivity == Sensitivity.personal  # the AI can't lower the code floor
    assert email.role == Role.identifier


def test_merge_keeps_ai_raising_sensitivity_and_fills_missing_columns():
    df = _sample("saas_churn")
    answer = understanding_from_rules(df, NPS={"sensitivity": Sensitivity.internal})
    answer.columns = [c for c in answer.columns if c.name != "Plan"]  # the AI skipped a column
    profile = ci.merge(profile_frame(df), answer)
    assert profile.column("NPS").sensitivity == Sensitivity.internal
    assert profile.column("Plan").role == Role.dimension
    assert profile.generated_by == "ai"


def test_invalid_main_metric_falls_back():
    df = _sample("saas_churn")
    answer = understanding_from_rules(df)
    answer.main_metric = "Plan"
    assert ci.merge(profile_frame(df), answer).main_metric == "Churned"


def test_build_profile_falls_back_to_rules_when_ai_fails(fake_claude):
    fake_claude.queue(fake_response(stop_reason="refusal"))
    profile = ci.build_profile(_sample("retail_sales"), filename="retail_sales.csv")
    assert profile.generated_by == "rules"
    assert profile.main_metric == "Revenue"


def test_no_personal_values_reach_claude(fake_claude):
    """The leak test: nothing from a private column may appear in the prompt."""
    df = _sample("hr_attrition")
    fake_claude.queue(fake_response(parsed=understanding_from_rules(df)))
    ci.build_profile(df, filename="hr_attrition.csv", session_id="leak")

    prompt = fake_claude.calls[0]["messages"][0]["content"]
    private = ["Full Name", "Work Email", "Mobile Number", "PAN Number", "Monthly Salary (INR)"]
    for column in private:
        for value in df[column].dropna().astype(str).unique():
            assert value not in prompt, f"{column} value leaked: {value}"
    # Salary statistics are private too.
    assert str(int(df["Monthly Salary (INR)"].median())) not in prompt
    # Column names are still sent so Claude can label them.
    assert "Monthly Salary (INR)" in prompt


def test_prompt_examples_skip_personal_looking_values():
    df = pd.DataFrame({"Notes": pd.array(["call me at ana@x.example", "ok"] * 10, dtype="string")})
    df.loc[0, "Notes"] = "ana@x.example"
    facts = ci.prompt_safe_facts(profile_frame(df))
    assert "ana@x.example" not in str(facts)


def _profile():
    df = _sample("saas_churn")
    return ci.merge(profile_frame(df), understanding_from_rules(df))


def test_edit_label_and_role():
    profile = ci.apply_edit(_profile(), "Seats", {"label": "Licences", "role": "dimension"})
    seats = profile.column("Seats")
    assert seats.label == "Licences"
    assert seats.aggregation == Aggregation.none
    assert set(seats.user_edited) == {"label", "role"}


def test_edit_main_metric():
    profile = ci.apply_edit(_profile(), "MRR (USD)", {"is_main_metric": True})
    assert profile.main_metric == "MRR (USD)"
    assert [c.name for c in profile.columns if c.is_main_metric] == ["MRR (USD)"]
    unset = ci.apply_edit(profile, "MRR (USD)", {"is_main_metric": False})
    assert unset.main_metric not in (None, "MRR (USD)")


def test_user_can_lower_sensitivity():
    profile = ci.apply_edit(_profile(), "Contact Email", {"sensitivity": "public"})
    assert profile.column("Contact Email").sensitivity == Sensitivity.public


@pytest.mark.parametrize(
    ("column", "changes", "message"),
    [
        ("Plan", {"role": "metric"}, "can't be totalled"),
        ("Plan", {"role": "time"}, "Only date columns"),
        ("Contact Email", {"role": "dimension"}, "Personal details"),
        ("MRR (USD)", {"aggregation": "rate"}, "doesn't fit"),
        ("Plan", {"is_main_metric": True}, "main metric"),
        ("Nope", {"label": "x"}, "isn't in this file"),
    ],
)
def test_invalid_edits(column, changes, message):
    with pytest.raises(ci.InvalidEdit, match=message):
        ci.apply_edit(_profile(), column, changes)


def test_domain_rules():
    profile = ci.rule_profile(profile_frame(_sample("hr_attrition")), "x.csv")
    assert profile.domain == Domain.hr


def test_ai_error_type_is_reexported():
    assert ci.ai.AIUnavailableError is AIUnavailableError
