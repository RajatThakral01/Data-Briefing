"""What drives the main outcome: real links in small files are found, noise is not."""

from __future__ import annotations

import numpy as np
import pandas as pd

from app.insights.drivers import analyse_drivers
from app.insights.playbooks import build_setup
from app.pipeline.column_intelligence import rule_profile
from app.pipeline.profiler import profile_frame


def _employees(n: int, planted: bool, seed: int = 3) -> pd.DataFrame:
    """An everyday-sized HR file; when planted, leaving depends on overtime and satisfaction."""
    rng = np.random.default_rng(seed)
    overtime = rng.choice(["Yes", "No"], n, p=[0.3, 0.7])
    satisfaction = rng.integers(1, 6, n)
    if planted:
        logit = -2.4 + 1.3 * (overtime == "Yes") - 0.45 * (satisfaction - 3)
        leaves = rng.random(n) < 1 / (1 + np.exp(-logit))
    else:
        leaves = rng.random(n) < 0.16
    return pd.DataFrame(
        {
            "Employee ID": [f"E{i:04d}" for i in range(n)],
            "Department": pd.array(
                rng.choice(["Sales", "Support", "Engineering", "Finance"], n), dtype="string"
            ),
            "Overtime": pd.array(overtime, dtype="string"),
            "Satisfaction (1-5)": satisfaction,
            "Tenure (years)": rng.integers(0, 15, n),
            "Attrition": pd.array(np.where(leaves, "Yes", "No"), dtype="string"),
        }
    )


def _drivers(df: pd.DataFrame):
    setup = build_setup(df, rule_profile(profile_frame(df), "employees.csv"))
    return analyse_drivers(df, setup)


def test_a_real_link_in_a_small_file_is_found():
    analysis, findings = _drivers(_employees(600, planted=True))
    assert analysis is not None
    assert analysis.target == "Attrition" or "Attrition" in analysis.target_label
    found = {d.feature for d in analysis.drivers}
    assert {"Overtime", "Satisfaction (1-5)"} <= found
    assert found <= {"Overtime", "Satisfaction (1-5)", "Department", "Tenure (years)"}
    assert analysis.model_score >= 0.65
    assert findings[0].evidence["model"] in {"boosting", "linear"}


def test_pure_noise_has_no_drivers():
    for seed in (1, 2, 3):
        analysis, findings = _drivers(_employees(600, planted=False, seed=seed))
        assert analysis is None
        assert findings == []
