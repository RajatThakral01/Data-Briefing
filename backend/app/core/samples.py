"""Registry of the built-in demo datasets (see samples/generate.py)."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from app.config import settings
from app.errors import NotFoundError


@dataclass(frozen=True)
class Sample:
    id: str
    title: str
    description: str
    filename: str
    domain: str


SAMPLES: dict[str, Sample] = {
    s.id: s
    for s in (
        Sample(
            "retail_sales",
            "Online store sales",
            "Two years of orders across 8 cities, 6 categories and 4 sales channels.",
            "retail_sales.csv",
            "retail",
        ),
        Sample(
            "saas_churn",
            "Software customer churn",
            "2,400 subscription customers with plans, usage, support tickets and who left.",
            "saas_churn.csv",
            "saas",
        ),
        Sample(
            "marketing_campaigns",
            "Marketing campaign results",
            "Weekly spend, leads, conversions and revenue across 6 channels.",
            "marketing_campaigns.csv",
            "marketing",
        ),
        Sample(
            "hr_attrition",
            "Employee attrition",
            "1,250 employees with roles, workload and satisfaction. Full of personal data.",
            "hr_attrition.csv",
            "hr",
        ),
    )
}


def get_sample(sample_id: str) -> Sample:
    sample = SAMPLES.get(sample_id)
    if sample is None:
        raise NotFoundError("We couldn't find that sample dataset.")
    return sample


def read_sample_bytes(sample: Sample) -> bytes:
    return (settings.samples_dir / sample.filename).read_bytes()


def list_samples() -> list[dict]:
    return [asdict(s) for s in SAMPLES.values()]
