"""Ask AI: question → SQL → checked → run → answer, plus starter questions."""

from __future__ import annotations

import logging
import time
from typing import Literal

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field

from app.ai import client as ai
from app.ai import numbers
from app.ask.answer import result_table, write_answer
from app.ask.dataset import Queryable
from app.ask.sandbox import QueryFailed, run
from app.ask.sql_writer import SqlPlan, write_sql
from app.ask.validator import Rejected, check
from app.insights.models import ChartSpec

logger = logging.getLogger(__name__)

MAX_QUESTION_CHARS = 500
MAX_CHART_POINTS = 60


class AskResult(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    question: str
    answer: str
    generated_by: Literal["ai", "template", "declined", "error"]
    interpretation: str = ""
    sql: str = ""
    table: dict | None = None
    chart: ChartSpec | None = None
    follow_ups: list[str] = Field(default_factory=list)
    seconds: float = 0.0
    raw: pd.DataFrame | None = Field(default=None, exclude=True)  # for the eval; never sent to the browser


def _allowed_words(q: Queryable) -> set[str]:
    words = numbers.name_tokens([c.name for c in q.columns] + [c.label for c in q.columns])
    if q.setup.period:
        words |= numbers.year_tokens(q.setup.period[0].year, q.setup.period[1].year)
    return words


def _chart(plan: SqlPlan, result: pd.DataFrame, table: dict) -> ChartSpec | None:
    if plan.chart == "none" or not plan.chart_x or not plan.chart_y:
        return None
    names = [c["name"] for c in table["columns"]]
    if plan.chart_x not in names or plan.chart_y not in names or not 2 <= len(result) <= MAX_CHART_POINTS:
        return None
    xi, yi = names.index(plan.chart_x), names.index(plan.chart_y)
    y_spec = table["columns"][yi]
    if y_spec["format"] in ("text", "date"):
        return None
    data = []
    for row_display, (_, row) in zip(table["rows"], result.iterrows(), strict=True):
        value = pd.to_numeric(pd.Series([row[plan.chart_y]]), errors="coerce").iloc[0]
        data.append({"x": row_display[xi], "value": None if pd.isna(value) else float(value)})
    return ChartSpec(
        type=plan.chart,
        title=plan.interpretation or y_spec["label"],
        x="x",
        y="value",
        x_label=table["columns"][xi]["label"],
        y_label=y_spec["label"],
        y_format=y_spec["format"] if y_spec["format"] != "count" else "count",
        unit=y_spec["unit"],
        data=data,
        horizontal=plan.chart == "bar" and (len(data) > 6 or any(len(d["x"]) > 14 for d in data)),
    )


def ask(q: Queryable, question: str, history: list[dict], *, session_id: str | None = None) -> AskResult:
    started = time.perf_counter()
    question = question.strip()[:MAX_QUESTION_CHARS]

    def done(**fields) -> AskResult:
        return AskResult(question=question, seconds=round(time.perf_counter() - started, 2), **fields)

    try:
        plan = write_sql(q, question, history, session_id=session_id)
    except ai.AIUnavailableError as exc:
        return done(answer=exc.message, generated_by="error")
    if not plan.can_answer:
        return done(answer=plan.reason or "This file can't answer that question.", generated_by="declined")

    result = None
    for attempt in range(2):
        try:
            checked = check(plan.sql, private=q.private)
            result = run(checked, q)
            break
        except (Rejected, QueryFailed) as exc:
            logger.info("Ask AI query failed (attempt %d): %s", attempt + 1, exc.message)
            if attempt == 1:
                break
            try:
                plan = write_sql(q, question, history, session_id=session_id, problem=(plan.sql, exc.message))
            except ai.AIUnavailableError as ai_exc:
                return done(answer=ai_exc.message, generated_by="error")
            if not plan.can_answer:
                return done(
                    answer=plan.reason or "This file can't answer that question.", generated_by="declined"
                )
    if result is None:
        return done(
            answer="I couldn't work that out from this file. Try asking it a different way.",
            generated_by="error",
            interpretation=plan.interpretation,
        )

    table = result_table(result, plan)
    if result.empty or (len(result) == 1 and result.isna().all(axis=None)):
        return done(
            answer=f"Nothing in this file matches that ({plan.interpretation.rstrip('.').lower()}).",
            generated_by="template",
            interpretation=plan.interpretation,
            sql=checked.sql,
            table=table,
        )
    answer, follow_ups, by = write_answer(
        question,
        plan,
        table,
        len(result),
        _allowed_words(q) | numbers.name_tokens([question]),  # "top 5", "Q4" may be repeated
        session_id=session_id,
    )
    return done(
        answer=answer,
        generated_by=by,
        interpretation=plan.interpretation,
        sql=checked.sql,
        table=table,
        chart=_chart(plan, result, table),
        follow_ups=follow_ups,
        raw=result,
    )


# ── Starter questions (no AI call) ───────────────────────────────────────────


def suggestions(q: Queryable) -> list[str]:
    setup = q.setup
    main = setup.main
    dims = setup.dimensions
    out: list[str] = []
    if dims:
        if main.additive:
            out.append(f"What is the total {main.phrase} by {dims[0].label.lower()}?")
        else:
            out.append(f"Which {dims[0].label.lower()} has the highest {main.phrase}?")
    if setup.time:
        out.append(f"How has {main.phrase} changed month by month?")
    for metric in setup.metrics:
        if metric.derived and len(dims) > 1:
            out.append(f"What is the {metric.phrase} for each {dims[1].label.lower()}?")
            break
    outcome = next((m for m in setup.outcomes if m.key != main.key), None)
    if outcome and dims:
        out.append(f"Which {dims[-1].label.lower()} has the highest {outcome.phrase}?")
    if len(out) < 4 and len(dims) > 1:
        out.append(f"Compare {main.phrase} across {dims[1].label.lower()} groups.")
    return list(dict.fromkeys(out))[:4]
