"""Ask AI API: a question in plain words, an answer with its table and chart.

The conversation (last 20 turns) is kept in the session, so follow-up
questions ("and in Pune?") work and a page refresh shows the same thread.
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections import OrderedDict
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from app.ask.dataset import Queryable, prepare
from app.ask.service import MAX_QUESTION_CHARS, ask, suggestions
from app.core import limits, sessions
from app.pipeline import artefacts
from app.pipeline.store import ensure_clean_frame, ensure_cleaning, ensure_profile

router = APIRouter(tags=["ask"])

CONVERSATION = "ask_conversation"
MAX_TURNS = 20
_CACHE_SIZE = 8

_lock = threading.Lock()
_cache: OrderedDict[tuple[str, str], Queryable] = OrderedDict()


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)


def _fingerprint(session_id: str) -> str:
    parts = [
        sessions.load_json(session_id, artefacts.PROFILE),
        sessions.load_json(session_id, artefacts.CLEANING),
    ]
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()


def queryable(session_id: str) -> Queryable:
    """The table Ask AI queries, rebuilt only when the columns or cleaning change."""
    sessions.get_meta(session_id)  # 404 if the session is gone
    profile = ensure_profile(session_id)
    plan = ensure_cleaning(session_id)
    key = (session_id, _fingerprint(session_id))
    with _lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
    q = prepare(ensure_clean_frame(session_id), profile, plan)
    with _lock:
        _cache[key] = q
        while len(_cache) > _CACHE_SIZE:
            _cache.popitem(last=False)
    return q


def _conversation(session_id: str) -> list[dict]:
    return sessions.load_json(session_id, CONVERSATION, default=[]) or []


@router.post("/datasets/{session_id}/ask")
def ask_question(session_id: str, body: Question, request: Request) -> dict[str, Any]:
    q = queryable(session_id)
    limits.check_and_count(request, "questions")
    history = [t for t in _conversation(session_id) if t.get("generated_by") in ("ai", "template")]
    result = ask(q, body.question, history, session_id=session_id).model_dump(mode="json")
    with _lock:
        turns = _conversation(session_id)
        turns.append(result)
        sessions.save_json(session_id, CONVERSATION, turns[-MAX_TURNS:])
    return result


@router.get("/datasets/{session_id}/ask")
def get_conversation(session_id: str) -> dict[str, Any]:
    sessions.get_meta(session_id)
    return {"turns": _conversation(session_id)}


@router.delete("/datasets/{session_id}/ask")
def clear_conversation(session_id: str) -> dict[str, Any]:
    sessions.get_meta(session_id)
    sessions.delete_json(session_id, CONVERSATION)
    return {"turns": []}


@router.get("/datasets/{session_id}/ask/suggestions")
def get_suggestions(session_id: str) -> dict[str, Any]:
    return {"suggestions": suggestions(queryable(session_id))}
