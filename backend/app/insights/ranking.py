"""Order findings by business impact, keep variety, and give facts stable ids."""

from __future__ import annotations

from collections import Counter

from app.insights.models import Finding

MAX_PER_KIND = 2
_KIND_LIMITS = {"concentration": 1}
BRIEFING_SIZE = 6


def rank(findings: list[Finding]) -> list[Finding]:
    """Most important first. The top of the list mixes kinds of patterns;
    near-repeats (same metric and dimension) move down to "more patterns"."""
    ordered = sorted(findings, key=lambda f: -f.impact)
    top: list[Finding] = []
    rest: list[Finding] = []
    kinds: Counter = Counter()
    seen: set[tuple] = set()
    for finding in ordered:
        pair = (finding.metric, finding.dimension)
        limit = _KIND_LIMITS.get(finding.kind, MAX_PER_KIND)
        if len(top) < BRIEFING_SIZE * 2 and kinds[finding.kind] < limit and pair not in seen:
            top.append(finding)
            kinds[finding.kind] += 1
            if finding.dimension:
                seen.add(pair)
        else:
            rest.append(finding.model_copy(update={"evidence": {**finding.evidence, "more": True}}))
    return number([*top, *rest])


def for_briefing(findings: list[Finding]) -> list[Finding]:
    """The findings worth telling: the varied top of the ranking, without near-repeats."""
    return [f for f in findings if not f.evidence.get("more")][:BRIEFING_SIZE]


def number(findings: list[Finding], start: int = 1) -> list[Finding]:
    """Ids f1, f2, ... and fact ids "f1.value", used as placeholders by the briefing."""
    out = []
    for i, finding in enumerate(findings, start=start):
        fid = f"f{i}"
        facts = {
            name: fact.model_copy(update={"id": f"{fid}.{name}"}) for name, fact in finding.facts.items()
        }
        evidence = {**finding.evidence, "check": finding.id}
        out.append(finding.model_copy(update={"id": fid, "facts": facts, "evidence": evidence}))
    return out
