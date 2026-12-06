"""What drives the main outcome: two candidate models, cross-validated, plus permutation importance.

Only run for yes/no outcomes and averages (totals are driven by volume). A regularised gradient
boosting and a linear model are scored on the same five folds; the better one is kept, and only when its
mean score on unseen data clearly beats guessing. One random split was too noisy on everyday-sized files
(hundreds of rows): it hid real links. Importance is measured on each fold's unseen part. Every driver is
explained with group values computed by code, never with model internals. Private numeric columns (e.g.
salary) may be used, but are only ever shown as bands of at least ten rows.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import r2_score, roc_auc_score
from sklearn.model_selection import KFold, StratifiedKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from app.insights import charts
from app.insights.detectors import P_VALUE, Facts, impact, p_two_proportions
from app.insights.metrics import MIN_GROUP_ROWS, Metric, by_group, format_value, show, yes_mask
from app.insights.models import Driver, DriverAnalysis, Finding, FindingKind
from app.insights.playbooks import Setup, base_metric

logger = logging.getLogger(__name__)

MAX_ROWS = 20_000  # into the model; five folds of two models stay within a few seconds
MAX_CATEGORIES = 15
MIN_ROWS = 200
MIN_AUC = 0.65
MIN_R2 = 0.10
MIN_IMPORTANCE = 0.05
FOLDS = 5
REPEATS = 3  # permutation repeats per fold
SEED = 7


def _boosting(X: pd.DataFrame, classify: bool) -> Any:
    """Shallow trees and larger leaves: picks up curves and interactions without memorising small files."""
    params = {
        "max_iter": 200,
        "learning_rate": 0.05,
        "max_depth": 3,
        "min_samples_leaf": 20,
        "l2_regularization": 1.0,
        "categorical_features": "from_dtype",
        "random_state": SEED,
    }
    return HistGradientBoostingClassifier(**params) if classify else HistGradientBoostingRegressor(**params)


def _linear(X: pd.DataFrame, classify: bool) -> Any:
    """Straight-line effects: holds up on small files where trees overfit."""
    categories = [c for c in X.columns if isinstance(X[c].dtype, pd.CategoricalDtype)]
    numbers = [c for c in X.columns if c not in categories]
    prepare = ColumnTransformer(
        [
            ("categories", OneHotEncoder(handle_unknown="ignore"), categories),
            ("numbers", make_pipeline(SimpleImputer(strategy="median"), StandardScaler()), numbers),
        ]
    )
    model = LogisticRegression(max_iter=2000) if classify else Ridge(alpha=1.0)
    return make_pipeline(prepare, model)


CANDIDATES = {"boosting": _boosting, "linear": _linear}


@dataclass
class _Fit:
    name: str
    score: float  # mean over the folds, on data each fold's model had not seen
    importances: pd.DataFrame  # one row per fold, one column per feature


def _score(model: Any, X: pd.DataFrame, y: pd.Series, classify: bool) -> float:
    if classify:
        return float(roc_auc_score(y, model.predict_proba(X)[:, 1]))
    return float(r2_score(y, model.predict(X)))


def _cross_validate(X: pd.DataFrame, y: pd.Series, classify: bool) -> _Fit | None:
    """Score every candidate on the same folds; return the best, with its held-out importances."""
    splitter = (
        StratifiedKFold(FOLDS, shuffle=True, random_state=SEED)
        if classify
        else KFold(FOLDS, shuffle=True, random_state=SEED)
    )
    folds = list(splitter.split(X, y))
    best: _Fit | None = None
    for name, make in CANDIDATES.items():
        scores, importances = [], []
        try:
            for train, test in folds:
                model = make(X, classify).fit(X.iloc[train], y.iloc[train])
                scores.append(_score(model, X.iloc[test], y.iloc[test], classify))
                result = permutation_importance(
                    model,
                    X.iloc[test],
                    y.iloc[test],
                    n_repeats=REPEATS,
                    random_state=SEED,
                    scoring="roc_auc" if classify else "r2",
                )
                importances.append(result.importances_mean)
        except Exception:  # noqa: BLE001 - one candidate failing must not stop the other
            logger.warning("Driver model %s failed", name, exc_info=True)
            continue
        fit = _Fit(name, float(np.mean(scores)), pd.DataFrame(importances, columns=X.columns))
        logger.info("Driver model %s: %.3f", name, fit.score)
        if best is None or fit.score > best.score:
            best = fit
    return best


def _target(setup: Setup) -> Metric | None:
    if setup.main.kind in ("rate", "average"):
        return setup.main
    return next((m for m in setup.outcomes if m.higher_is_better is False), None)


def _features(df: pd.DataFrame, setup: Setup, target: Metric) -> dict[str, dict]:
    """Feature name -> {label, kind (category|number), private, metric}."""
    features: dict[str, dict] = {}
    for dim in setup.dimensions:
        if dim.name != target.column:
            features[dim.name] = {"label": dim.label, "kind": "category", "private": False, "column": dim}
    for metric in setup.metrics:
        if metric.derived or not metric.column or metric.column == target.column or metric.kind == "rate":
            continue
        features[metric.column] = {
            "label": metric.label,
            "kind": "number",
            "private": False,
            "metric": metric,
        }
    for column in setup.private_numeric:
        metric = base_metric(column, df)
        if metric:
            features[column.name] = {
                "label": column.label,
                "kind": "number",
                "private": True,
                "metric": metric,
            }
    return features


def _matrix(df: pd.DataFrame, features: dict[str, dict]) -> pd.DataFrame:
    X = pd.DataFrame(index=df.index)
    for name, info in features.items():
        if info["kind"] == "category":
            values = df[name].astype("string").fillna("Unknown")
            top = values.value_counts().index[:MAX_CATEGORIES]
            X[name] = values.where(values.isin(top), "Other").astype("category")
        else:
            X[name] = pd.to_numeric(df[name], errors="coerce").astype(float)
    return X


def _drop_leaks(X: pd.DataFrame, y: pd.Series, features: dict[str, dict]) -> None:
    for name in [n for n, info in features.items() if info["kind"] == "number"]:
        col = X[name]
        if col.notna().sum() < 10 or col.nunique() < 2:
            X.drop(columns=name, inplace=True)
            continue
        corr = col.corr(y.astype(float))
        if np.isfinite(corr) and abs(corr) >= 0.95:
            logger.info("Driver analysis skipped %s: it mirrors the target", name)
            X.drop(columns=name, inplace=True)


def _bands(df: pd.DataFrame, name: str, metric: Metric) -> tuple[pd.Series, list[str]] | None:
    """Quartile bands with readable labels, low to high."""
    values = pd.to_numeric(df[name], errors="coerce")
    try:
        cut = pd.qcut(values, q=4, duplicates="drop")
    except ValueError:
        return None
    if cut.cat.categories.size < 2:
        return None
    labels = {}
    for i, interval in enumerate(cut.cat.categories):
        low = values.min() if i == 0 else interval.left
        start = format_value(low, metric.format, metric.unit)
        labels[interval] = f"{start} to {format_value(interval.right, metric.format, metric.unit)}"
    return cut.map(labels).astype("string"), list(labels.values())


def _explain(df: pd.DataFrame, name: str, info: dict, target: Metric) -> tuple[dict, pd.DataFrame] | None:
    """Highest and lowest group for a driver, e.g. "Monthly: 23.6% vs Annual: 5.0%"."""
    key, frame, order = name, df, None
    if info["kind"] == "number":
        banded = _bands(df, name, info["metric"])
        if banded is None:
            return None
        key = "_band"
        frame = df.assign(_band=banded[0])
        order = banded[1]
    g = by_group(frame, target, key, min_rows=MIN_GROUP_ROWS)
    if len(g) < 2:
        return None
    if order:
        rank = {band: i for i, band in enumerate(order)}  # blanks ("Unknown") go last
        g = g.assign(_order=g[key].map(rank).fillna(len(order))).sort_values("_order").drop(columns="_order")
    high, low = g.loc[g["value"].idxmax()], g.loc[g["value"].idxmin()]
    if (
        target.kind == "rate"
        and p_two_proportions(high["num"], high["den"], low["num"], low["den"]) >= P_VALUE
    ):
        return None  # the model leans on it, but the difference people would see is not clear
    yes_no = set(g[key].str.lower()) <= {"yes", "no", "true", "false", "unknown"}
    prefix = f"{info['label']} " if info["kind"] == "number" or yes_no else ""
    detail = {
        "summary": f"{prefix}{high[key]}: {show(high['value'], target)} "
        f"vs {low[key]}: {show(low['value'], target)}",
        "high_group": str(high[key]),
        "high_value": float(high["value"]),
        "low_group": str(low[key]),
        "low_value": float(low["value"]),
    }
    return detail, g.rename(columns={key: "x"}).reset_index(drop=True)


def analyse_drivers(df: pd.DataFrame, setup: Setup) -> tuple[DriverAnalysis | None, list[Finding]]:
    target = _target(setup)
    if target is None:
        return None, []
    data = df[df[target.column].notna()]
    if len(data) < MIN_ROWS:
        return None, []
    if len(data) > MAX_ROWS:
        data = data.sample(MAX_ROWS, random_state=SEED)
    features = _features(data, setup, target)
    if not features:
        return None, []

    classify = target.kind == "rate"
    if classify:
        y = yes_mask(data[target.column], target.positive).astype(int)
        if y.nunique() < 2 or min(y.mean(), 1 - y.mean()) * len(y) < 30:
            return None, []
    else:
        y = pd.to_numeric(data[target.column], errors="coerce")
        keep = y.notna()
        data, y = data[keep], y[keep]

    X = _matrix(data, features)
    _drop_leaks(X, y, features)
    if X.shape[1] == 0:
        return None, []
    X, y = X.reset_index(drop=True), y.reset_index(drop=True)
    fit = _cross_validate(X, y, classify)
    if fit is None:
        return None, []
    score = fit.score
    if score < (MIN_AUC if classify else MIN_R2):
        logger.info("Driver model not reliable enough (best: %s, score %.3f)", fit.name, score)
        return None, []

    # Keep only importances clearly above zero across the folds (mean minus two standard errors).
    mean = fit.importances.mean()
    error = fit.importances.std(ddof=1) / np.sqrt(len(fit.importances))
    raw = pd.Series(np.where(mean - 2 * error > 0, mean, 0.0), index=X.columns)
    if raw.sum() <= 0:
        return None, []
    share = (raw / raw.sum()).sort_values(ascending=False)

    drivers: list[Driver] = []
    charts_by_driver = {}
    for name, importance in share.items():
        if importance < MIN_IMPORTANCE or len(drivers) >= 5:
            break
        explained = _explain(data, name, features[name], target)
        if explained is None:
            continue
        detail, groups = explained
        drivers.append(
            Driver(
                feature=name, label=features[name]["label"], importance=round(float(importance), 4), **detail
            )
        )
        charts_by_driver[name] = groups
    if not drivers:
        return None, []

    analysis = DriverAnalysis(
        target=target.key,
        target_label=target.title,
        model_score=round(score, 3),
        score_name="roc_auc" if classify else "r2",
        drivers=drivers,
    )
    facts = Facts()
    names = []
    for i, driver in enumerate(drivers, start=1):
        names.append(driver.label)
        facts.text(f"driver{i}", driver.label, f"Driver {i}")
        facts.add(f"driver{i}_share", driver.importance * 100, f"{driver.importance * 100:.0f}%", "percent",
                  f"Share of the explained differences due to {driver.label}")  # fmt: skip
        facts.text(
            f"driver{i}_high", driver.high_group, f"{driver.label}: group with the highest {target.phrase}"
        )
        facts.metric(
            f"driver{i}_high_value", driver.high_value, target, f"{target.label} for {driver.high_group}"
        )
        facts.text(
            f"driver{i}_low", driver.low_group, f"{driver.label}: group with the lowest {target.phrase}"
        )
        facts.metric(
            f"driver{i}_low_value", driver.low_value, target, f"{target.label} for {driver.low_group}"
        )
    top = drivers[0]
    listed = ", ".join(names[:-1]) + (f" and {names[-1]}" if len(names) > 1 else names[0])
    title = (
        f"{listed} explain most of the differences in {target.phrase}. "
        f"The biggest is {top.label} ({top.summary})."
    )
    if len(names) == 1:
        title = f"{top.label} explains most of the differences in {target.phrase} ({top.summary})."
    finding = Finding(
        id=f"driver:{target.key}",
        kind=FindingKind.driver,
        title=title,
        explanation="Found by a model that learns which factors best predict "
        f"{target.phrase}, checked on data it had not seen.",
        action=f"Start with {top.label}: it has the strongest link to {target.phrase}.",
        metric=target.key,
        dimension=top.feature,
        facts=facts.items,
        impact=impact(setup, FindingKind.driver, target, 0.6 + (score - 0.5), 1.0),
        chart=charts.bar(
            f"{target.label} by {top.label.lower()}",
            target,
            charts_by_driver[top.feature],
            "x",
            dimension_label=top.label,
        ),
        evidence={"score": analysis.model_score, "score_name": analysis.score_name, "model": fit.name},
    )
    return analysis, [finding]
