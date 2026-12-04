"""Getting data in: file uploads and built-in samples."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, File, Request, UploadFile

from app.config import settings
from app.core import limits, samples, sessions
from app.core.files import FileRejected, load_table

router = APIRouter(tags=["datasets"])


def _summary(meta: dict[str, Any]) -> dict[str, Any]:
    return {
        "session_id": meta["session_id"],
        "filename": meta["filename"],
        "source": meta["source"],
        "rows": meta["rows"],
        "columns": meta["columns"],
        "expires_in_hours": settings.session_ttl_seconds // 3600,
    }


@router.get("/samples")
def list_samples() -> list[dict[str, Any]]:
    return samples.list_samples()


@router.post("/datasets")
async def upload_dataset(request: Request, file: UploadFile = File(...)) -> dict[str, Any]:
    limits.check_and_count(request, "files")
    # Read one byte past the limit so oversize files are rejected without
    # loading arbitrarily large bodies into memory.
    content = await file.read(settings.max_upload_bytes + 1)
    if len(content) > settings.max_upload_bytes:
        limit_mb = settings.max_upload_bytes // (1024 * 1024)
        raise FileRejected(f"This file is larger than {limit_mb} MB. Please upload a smaller file.")
    df = load_table(content)
    filename = (file.filename or "upload").rsplit("/", 1)[-1][:200]
    meta = sessions.create_session(df, filename=filename, source="upload")
    return _summary(meta)


@router.post("/datasets/samples/{sample_id}")
def load_sample(sample_id: str, request: Request) -> dict[str, Any]:
    sample = samples.get_sample(sample_id)
    limits.check_and_count(request, "files")
    df = load_table(samples.read_sample_bytes(sample))
    meta = sessions.create_session(df, filename=sample.filename, source=f"sample:{sample.id}")
    return _summary(meta)


@router.get("/datasets/{session_id}")
def get_dataset(session_id: str) -> dict[str, Any]:
    return _summary(sessions.get_meta(session_id))
