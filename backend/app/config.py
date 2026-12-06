"""Application settings, read once from the environment.

Every tunable limit lives here so the rest of the code never reads os.environ
directly. Values can be overridden with environment variables of the same name.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent

# The project keeps a single .env at the repository root.
load_dotenv(PROJECT_DIR / ".env")


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() not in ("0", "false", "no", "off")


EFFORT_LEVELS = ("low", "medium", "high")
DEFAULT_LIMITS_SALT = "data-briefing"


def _effort(name: str, default: str) -> str:
    raw = (os.getenv(name) or "").strip().lower()
    return raw if raw in EFFORT_LEVELS else default


def _list(name: str, default: list[str]) -> list[str]:
    raw = os.getenv(name)
    if not raw:
        return default
    return [item.strip() for item in raw.split(",") if item.strip()]


@dataclass
class Settings:
    # Claude — the only model the product uses.
    claude_model: str = "claude-haiku-5-5"
    # USD per million tokens (prompts up to 100K tokens).
    claude_input_price_per_mtok: float = 0.10
    claude_output_price_per_mtok: float = 0.50
    claude_timeout_seconds: float = 90.0
    # How hard the model thinks: low (fastest, cheapest), medium or high. Unknown values fall back to low.
    claude_effort: str = field(default_factory=lambda: _effort("CLAUDE_EFFORT", "low"))
    # AI_ENABLED=false switches every AI step to its fallback (rules, templates) without a network call:
    # for tests of the full flow and as an emergency off switch.
    ai_enabled: bool = field(default_factory=lambda: _bool("AI_ENABLED", True))

    # Public demo protection. 0 switches a limit off.
    daily_spend_cap_usd: float = field(default_factory=lambda: _float("DAILY_SPEND_CAP_USD", 2.0))
    limit_files_per_day: int = field(default_factory=lambda: _int("LIMIT_FILES_PER_DAY", 10))
    limit_analyses_per_day: int = field(default_factory=lambda: _int("LIMIT_ANALYSES_PER_DAY", 15))
    limit_questions_per_day: int = field(default_factory=lambda: _int("LIMIT_QUESTIONS_PER_DAY", 40))
    # Behind a reverse proxy the client address comes from X-Forwarded-For; trust it only there.
    trust_proxy: bool = field(default_factory=lambda: _bool("TRUST_PROXY", False))
    # Visitors are counted by a salted hash of their address. Behind a proxy (a real deployment) the
    # backend refuses to start with the public default.
    limits_salt: str = field(default_factory=lambda: os.getenv("LIMITS_SALT") or DEFAULT_LIMITS_SALT)
    # /docs and /openapi.json: on locally, off in a real deployment (TRUST_PROXY=true) unless asked for.
    api_docs: bool = field(default_factory=lambda: _bool("API_DOCS", not _bool("TRUST_PROXY", False)))

    # Uploads
    max_upload_bytes: int = field(default_factory=lambda: _int("MAX_UPLOAD_MB", 20) * 1024 * 1024)
    max_rows: int = field(default_factory=lambda: _int("MAX_ROWS", 200_000))
    max_columns: int = field(default_factory=lambda: _int("MAX_COLUMNS", 150))

    # Sessions
    session_ttl_seconds: int = field(default_factory=lambda: _int("SESSION_TTL_HOURS", 24) * 3600)

    # HTTP
    allowed_origins: list[str] = field(
        default_factory=lambda: _list("ALLOWED_ORIGINS", ["http://localhost:3000", "http://127.0.0.1:3000"])
    )

    # Paths
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("DATA_DIR", BACKEND_DIR / "data")))
    samples_dir: Path = BACKEND_DIR / "samples"

    @property
    def sessions_dir(self) -> Path:
        return self.data_dir / "sessions"

    @property
    def audit_db_path(self) -> Path:
        return self.data_dir / "audit.db"


settings = Settings()
