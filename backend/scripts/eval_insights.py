"""Run the full pipeline with real Claude on the samples and print the briefings.

For the manual "are the top findings useful?" review. Costs about a cent per
run, so it is not part of CI. From the backend folder:

    python -m scripts.eval_insights [sample_id ...]
"""

from __future__ import annotations

import sys
import time

from app.ai.audit import usage_summary
from app.core.files import load_table
from app.core.samples import SAMPLES, read_sample_bytes
from app.insights.engine import run_analysis
from app.pipeline.cleaning import build_plan, replay
from app.pipeline.column_intelligence import build_profile


def main(sample_ids: list[str]) -> None:
    for sample_id in sample_ids:
        sample = SAMPLES[sample_id]
        session = f"eval_insights_{sample_id}_{int(time.time())}"
        started = time.perf_counter()
        raw = load_table(read_sample_bytes(sample))
        profile = build_profile(raw, filename=sample.filename, session_id=session)
        plan = build_plan(raw, profile, session_id=session)
        analysis = run_analysis(replay(raw, plan), profile, plan, session_id=session)
        seconds = time.perf_counter() - started
        usage = usage_summary(session)

        briefing = analysis.briefing
        print(f"\n{'=' * 100}\n{sample_id}: {analysis.title}  ({briefing.generated_by} briefing)")
        print(
            f"time {seconds:.1f}s  {analysis.timings}  "
            f"Claude calls {usage['calls']}  ${usage['cost_usd']:.4f}"
        )
        print(f"\nHEADLINE  {briefing.headline}\nSUMMARY   {briefing.summary}\n")
        for section in briefing.sections:
            print(f"[{section.finding_id}] {section.headline}")
            print(f"     {section.story}")
            print(f"     -> {section.action}")
        print("\nFindings (code):")
        for finding in analysis.findings[1:10]:
            more = " (more)" if finding.evidence.get("more") else ""
            print(f"  {finding.id} {finding.impact:.2f} {finding.kind.value}{more}: {finding.title}")


if __name__ == "__main__":
    main(sys.argv[1:] or list(SAMPLES))
