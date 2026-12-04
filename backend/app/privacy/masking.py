"""Masking of personal and sensitive values.

Used for everything a person sees or downloads, so private values are never
shown in full unless the user explicitly asks for an unmasked export.
"""

from __future__ import annotations

import re
from typing import Any

import pandas as pd

from app.pipeline.models import DatasetProfile, SemanticType

DOT = "•"


def _mask_email(value: str) -> str:
    local, _, domain = value.partition("@")
    return f"{local[:1]}***@{domain}" if domain else "***"


def _mask_phone(value: str) -> str:
    digits = [c for c in value if c.isdigit()]
    if len(digits) < 4:
        return "***"
    return "*" * (len(digits) - 2) + "".join(digits[-2:])


def _mask_name(value: str) -> str:
    parts = [p for p in re.split(r"\s+", value.strip()) if p]
    return " ".join(f"{p[0]}." for p in parts) if parts else "***"


def _mask_id(value: str) -> str:
    compact = re.sub(r"\s", "", value)
    return DOT * max(len(compact) - 2, 3) + compact[-2:] if len(compact) > 4 else DOT * 4


def mask_value(value: Any, semantic_type: SemanticType) -> Any:
    if value is None or (isinstance(value, float) and pd.isna(value)) or value is pd.NA:
        return None
    text = str(value)
    if semantic_type == SemanticType.email:
        return _mask_email(text)
    if semantic_type == SemanticType.phone:
        return _mask_phone(text)
    if semantic_type == SemanticType.person_name:
        return _mask_name(text)
    if semantic_type == SemanticType.government_id:
        return _mask_id(text)
    return DOT * 4


def mask_frame(df: pd.DataFrame, profile: DatasetProfile) -> pd.DataFrame:
    """Return a copy with every personal or highly sensitive column masked."""
    masked = df.copy()
    for column in profile.columns:
        if column.sensitivity.is_private and column.name in masked.columns:
            masked[column.name] = (
                masked[column.name].map(lambda v, t=column.semantic_type: mask_value(v, t)).astype("string")
            )
    return masked
