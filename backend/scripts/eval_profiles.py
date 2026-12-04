"""Score Column Intelligence with real Claude against the golden expectations.

Costs a few cents per run, so it is not part of CI. From the backend folder:

    python -m scripts.eval_profiles
"""

from __future__ import annotations

from app.core.files import load_table
from app.core.samples import SAMPLES, read_sample_bytes
from app.pipeline.column_intelligence import build_profile
from tests.golden.profiles import score


def main() -> None:
    total_columns = total_right = 0
    for sample in SAMPLES.values():
        df = load_table(read_sample_bytes(sample))
        profile = build_profile(df, filename=sample.filename, session_id="eval_profiles")
        result = score(sample.id, profile)
        n = len(profile.columns)
        total_columns += n
        total_right += round(result["accuracy"] * n)
        print(f"\n{sample.id}  ({profile.generated_by})  {profile.domain.value}: {profile.title}")
        print(
            f"  accuracy {result['accuracy']:.0%}   main metric {profile.main_metric} ok={result['main_ok']}"
        )
        for item in result["wrong"]:
            print(f"  wrong   {item}")
        for item in result["privacy_misses"]:
            print(f"  PRIVACY {item}")
    print(f"\nOverall: {total_right}/{total_columns} = {total_right / total_columns:.1%}")


if __name__ == "__main__":
    main()
