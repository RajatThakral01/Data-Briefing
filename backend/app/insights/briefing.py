"""The briefing: findings turned into a short story for a business reader.

Claude chooses the words and the order, but never writes a number. It gets
each number as a placeholder (``{f1.value}``), and code fills them in. A
verifier rejects any text with an unknown placeholder or a digit Claude typed
itself; after one retry with the verifier's message, a template briefing
written by code is used instead.
"""

from __future__ import annotations

import json
import logging
import re

from pydantic import BaseModel, Field

from app.ai import client as ai
from app.ai import numbers
from app.ai.prompts import PRODUCT_SYSTEM, data_block
from app.insights.models import Briefing, BriefingSection, Fact, Finding, FindingKind
from app.insights.playbooks import Setup
from app.insights.ranking import for_briefing

logger = logging.getLogger(__name__)

PLACEHOLDER_RE = re.compile(r"\{(f\d+\.[a-z0-9_]+)\}")
ROWS_FACT = "f0.rows"  # the row count, so "6,200 orders" can be written without typing digits
PERIOD_FACT = "f0.period"  # "January 2024 to December 2025"


class AISection(BaseModel):
    finding_id: str = Field(description="The id of the finding this section is about, e.g. f2")
    headline: str = Field(description="At most 12 words")
    story: str = Field(description="One to three sentences: what happened and why it matters")
    action: str = Field(description="One concrete next step, starting with a verb")


class AIBriefing(BaseModel):
    headline: str = Field(description="One sentence: the single most important thing")
    summary: str = Field(description="Two or three sentences that set the scene")
    sections: list[AISection]


_INSTRUCTIONS = """\
Write a short business briefing about this data for a busy business owner who is not an analyst.

Rules:
- Every number must be written as one of the placeholders given, exactly as shown, e.g. {f1.value}.
  Never type a digit yourself, and never estimate, round, add up or compare numbers on your own.
- Only say what the findings say. For drivers, say "linked with", not "causes".
- Plain words. No jargon such as "statistically significant", "p-value", "model", "correlation" or "outlier".
- Write one section per finding, most important first (you may reorder, and skip a finding that adds nothing).
- Group names from the data (cities, plans, channels...) and dates can be written as they are.
- Actions must be specific to the finding and doable this month."""


# ── Facts and placeholders ───────────────────────────────────────────────────


def fact_table(findings: list[Finding]) -> dict[str, Fact]:
    return {fact.id: fact for finding in findings for fact in finding.facts.values()}


def with_placeholders(text: str, finding: Finding) -> str:
    """Replace the numbers in a code-written sentence by their placeholders."""
    facts = sorted(
        (f for f in finding.facts.values() if f.format != "text"), key=lambda f: -len(f.display)
    )  # fmt: skip
    for fact in facts:
        pattern = rf"(?<![\w.]){re.escape(fact.display)}(?![\w])"
        text = re.sub(pattern, lambda _m, fact=fact: "{" + fact.id + "}", text)
    return text


_REPEATED_NOUN_RE = re.compile(r"\b(\d[\d,.]*) ((?:[A-Za-z]+ ){0,2}[A-Za-z]+) \2\b")
# The row count already carries its noun ("4,369 orders"); Claude sometimes adds a fuller one after it
# ("{dataset.rows} wholesale orders"). Keep the fuller phrase: "4,369 wholesale orders".
_NOUN_THEN_FULLER_NOUN_RE = re.compile(r"\b(\d[\d,.]*) ([A-Za-z]+) ((?:[A-Za-z]+ ){1,2})\2\b")
# Or the plural, then the same word starting a fuller name: "810 employees employee records".
_PLURAL_THEN_FULLER_NOUN_RE = re.compile(r"\b(\d[\d,.]*) ([A-Za-z]+)s (?=\2 [A-Za-z]+)")
# Change facts already read "up 27.9%" / "down 7.3%"; Claude sometimes puts its own verb in front
# ("are up {f1.change}", "fell {f2.change}"). Keep one word for the direction.
_UP_VERBS = r"up|rose|grew|increased|climbed|jumped|gained|rising|growing|increasing"
_DOWN_VERBS = r"down|fell|dropped|declined|decreased|slipped|shrank|falling|dropping|declining"
_DOUBLE_UP_RE = re.compile(rf"\b({_UP_VERBS})( by)? up (?=[\d₹$€£])", re.I)
_DOUBLE_DOWN_RE = re.compile(rf"\b({_DOWN_VERBS})( by)? down (?=[\d₹$€£])", re.I)


def render(text: str, facts: dict[str, Fact]) -> str:
    out = numbers.render(text, PLACEHOLDER_RE, {k: f.display for k, f in facts.items()})
    out = _REPEATED_NOUN_RE.sub(r"\1 \2", out)  # "{f0.rows} order lines" -> not "order lines order lines"
    out = _NOUN_THEN_FULLER_NOUN_RE.sub(r"\1 \3\2", out)  # not "4,369 orders wholesale orders"
    out = _PLURAL_THEN_FULLER_NOUN_RE.sub(r"\1 ", out)  # not "810 employees employee records"
    out = _DOUBLE_UP_RE.sub(
        lambda m: f"{m.group(1)}{m.group(2) or ''} ", out
    )  # "are up up 5%" -> "are up 5%"
    return _DOUBLE_DOWN_RE.sub(lambda m: f"{m.group(1)}{m.group(2) or ''} ", out)


_STRIP = numbers.STRIP


def _allowed_corpus(setup: Setup, findings: list[Finding]) -> set[str]:
    """Whole words that legitimately contain digits: column names and labels ("Support
    Tickets (90d)") and group names ("Tier 2"). Numbers themselves always come from placeholders."""
    parts = [setup.profile.title]
    for column in setup.profile.columns:
        parts += [column.name, column.label]
    for finding in findings:
        parts += [finding.segment or "", finding.dimension or ""]
    tokens = numbers.name_tokens(parts)
    if setup.period:  # years inside the data's period can be named ("since 2024")
        tokens |= numbers.year_tokens(setup.period[0].year, setup.period[1].year)
    return tokens


def verify(
    briefing: AIBriefing, facts: dict[str, Fact], corpus: set[str], finding_ids: set[str]
) -> list[str]:
    errors: list[str] = []
    texts = [("headline", briefing.headline), ("summary", briefing.summary)]
    for i, section in enumerate(briefing.sections):
        if section.finding_id not in finding_ids:
            errors.append(f"Section {i + 1} refers to an unknown finding '{section.finding_id}'.")
        texts += [
            (f"section {i + 1} {name}", getattr(section, name)) for name in ("headline", "story", "action")
        ]
    if not briefing.sections:
        errors.append("The briefing needs at least one section.")
    copyable = [f.display for f in facts.values() if f.format == "text"]  # names and dates
    for where, text in texts:
        errors += numbers.typed_numbers(where, text, PLACEHOLDER_RE, facts, corpus, copyable)
    return errors


# ── Writers ──────────────────────────────────────────────────────────────────


def _period_text(setup: Setup) -> str:
    start, end = setup.period
    return f"{start:%B %Y} to {end:%B %Y}"


def _payload(setup: Setup, kpis: Finding, findings: list[Finding], row_count: int) -> dict:
    def facts_of(finding: Finding) -> list[dict]:
        return [
            {"placeholder": "{" + f.id + "}", "means": f.label, "value": f.display}
            for f in finding.facts.values()
        ]

    return {
        "dataset": {
            "title": setup.profile.title,
            "what_one_row_is": setup.profile.row_meaning,
            "domain": setup.profile.domain.value,
            "rows": f"{{{ROWS_FACT}}}",
            "period": f"{{{PERIOD_FACT}}}" if setup.time and setup.period else None,
        },
        "headline_numbers": facts_of(kpis),
        "findings": [
            {
                "id": f.id,
                "kind": f.kind.value,
                "statement": with_placeholders(f.title, f),
                "context": f.explanation,
                "confidence": f.confidence,
                "facts": facts_of(f),
            }
            for f in findings
        ],
    }


def ai_briefing(
    setup: Setup, kpis: Finding, findings: list[Finding], row_count: int, *, session_id: str | None
) -> Briefing:
    """Raises AIUnavailableError when Claude can't produce a briefing that passes the verifier."""
    findings = for_briefing(findings)
    facts = fact_table([kpis, *findings])
    facts[ROWS_FACT] = Fact(
        id=ROWS_FACT,
        value=row_count,
        display=f"{row_count:,} {setup.singular if row_count == 1 else setup.plural}",
        format="count",
        label=f"number of {setup.plural} in the file (the placeholder includes the word)",
    )
    if setup.time and setup.period:  # a timeline, not just signup or hire dates
        facts[PERIOD_FACT] = Fact(id=PERIOD_FACT, display=_period_text(setup), format="text", label="period")
    corpus = _allowed_corpus(setup, findings)
    ids = {f.id for f in findings}
    prompt = "\n\n".join(
        [
            _INSTRUCTIONS,
            data_block(
                "briefing_input", json.dumps(_payload(setup, kpis, findings, row_count), ensure_ascii=False)
            ),
        ]
    )
    errors: list[str] = []
    for attempt in range(2):
        message = prompt
        if errors:
            message += (
                "\n\nYour previous answer was rejected:\n- " + "\n- ".join(errors[:10]) + "\nPlease fix it."
            )
        answer = ai.generate_structured(
            step="briefing" if attempt == 0 else "briefing_retry",
            prompt=message,
            schema=AIBriefing,
            system=PRODUCT_SYSTEM,
            session_id=session_id,
            max_tokens=6000,
        )
        errors = verify(answer, facts, corpus, ids)
        if not errors:
            return Briefing(
                headline=render(answer.headline, facts),
                summary=render(answer.summary, facts),
                sections=[
                    BriefingSection(
                        finding_id=s.finding_id,
                        headline=render(s.headline, facts),
                        story=render(s.story, facts),
                        action=render(s.action, facts),
                    )
                    for s in answer.sections
                ],
                generated_by="ai",
            )
        logger.warning("Briefing rejected by the verifier: %s", errors[:3])
    raise ai.AIUnavailableError()


def _short_headline(finding: Finding, setup: Setup) -> str:
    metric = setup.metric(finding.metric) if finding.metric else None
    phrase = metric.phrase if metric else "results"
    facts = finding.facts
    if finding.kind == FindingKind.seasonality:
        return f"{facts['month'].display} is the peak month"
    if finding.kind == FindingKind.anomaly:
        return f"An unusual {facts['when'].display.removeprefix('the ')}"
    if finding.kind == FindingKind.trend:
        rising = (facts["change"].value or 0) > 0
        return f"{phrase[:1].upper()}{phrase[1:]} is {'rising' if rising else 'falling'}"
    if finding.kind == FindingKind.driver:
        return f"What is linked with {phrase}"
    if finding.kind == FindingKind.risk_group:
        return f"Where {phrase} is highest"
    if finding.kind == FindingKind.concentration:
        return "A few groups bring most of the total"
    if finding.kind == FindingKind.mix_shift:
        return "The mix is shifting"
    if finding.kind == FindingKind.period_change:
        return f"{phrase[:1].upper()}{phrase[1:]} changed in the last period"
    where = finding.evidence.get("where")
    if where:
        return f"{phrase[:1].upper()}{phrase[1:]} differs {where}"
    dimension = setup.profile.column(finding.dimension) if finding.dimension else None
    if dimension:
        return f"{phrase[:1].upper()}{phrase[1:]} varies by {dimension.label.lower()}"
    return "A clear difference"


def template_briefing(setup: Setup, kpis: Finding, findings: list[Finding]) -> Briefing:
    top = for_briefing(findings)
    headline = top[0].title if top else kpis.title
    summary = f"In short: {kpis.title}"
    if top:
        summary += " Here is what stands out most."
    return Briefing(
        headline=headline,
        summary=summary,
        sections=[
            BriefingSection(
                finding_id=f.id,
                headline=_short_headline(f, setup),
                story=f"{f.title} {f.explanation}".strip(),
                action=f.action,
            )
            for f in top
        ],
        generated_by="template",
    )


def write_briefing(
    setup: Setup, kpis: Finding, findings: list[Finding], row_count: int, *, session_id: str | None = None
) -> Briefing:
    if not findings:
        return template_briefing(setup, kpis, findings)
    try:
        return ai_briefing(setup, kpis, findings, row_count, session_id=session_id)
    except ai.AIUnavailableError as exc:
        logger.warning("Briefing fell back to the template: %s", exc.message)
        return template_briefing(setup, kpis, findings)
