"""Application configuration.

Layering: environment variables (.env) provide defaults; runtime overrides live
in the SQLite ``settings`` table and are merged on top by ``get_runtime_settings``.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


def _b(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _i(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _f(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw)
    except ValueError:
        return default


@dataclass
class Settings:
    # paths
    root: Path = ROOT
    data_dir: Path = ROOT / "data"
    artifacts_dir: Path = ROOT / "data" / "artifacts"
    exports_dir: Path = ROOT / "data" / "exports"
    config_dir: Path = ROOT / "config"
    templates_dir: Path = ROOT / "config" / "templates"

    # database
    database_path: str = os.getenv("DATABASE_PATH", "data/outreach.db")

    # llm
    llm_api_key: str = os.getenv("DEEPSEEK_API_KEY", "")
    llm_base_url: str = os.getenv("LLM_BASE_URL", "https://api.deepseek.com")
    llm_model: str = os.getenv("LLM_MODEL", "deepseek-chat")
    llm_temperature: float = _f("LLM_TEMPERATURE", 0.2)

    # browser
    cdp_url: str = os.getenv("CDP_URL", "http://127.0.0.1:9222")

    # guardrails
    daily_dm_cap: int = _i("DAILY_DM_CAP", 15)
    min_delay_minutes: float = _f("MIN_DELAY_MINUTES", 8)
    max_delay_minutes: float = _f("MAX_DELAY_MINUTES", 25)
    dry_run: bool = _b("DRY_RUN", True)
    kill_switch: bool = _b("KILL_SWITCH", False)
    # Extra navigation per lead to settle "does this shop have a story?".
    # Off by default: /stories/<user>/ often 404s for accounts we don't follow.
    story_probe_viewer: bool = _b("STORY_PROBE_VIEWER", False)

    # api
    api_host: str = os.getenv("API_HOST", "127.0.0.1")
    api_port: int = _i("API_PORT", 8000)

    # derived / runtime
    targets_per_run: int = 3
    max_posts_per_hashtag: int = 30
    seen_cooldown_days: int = 30
    working_notes: str = ""

    def db_file(self) -> Path:
        p = Path(self.database_path)
        return p if p.is_absolute() else self.root / p

    def ensure_dirs(self) -> None:
        for d in (self.data_dir, self.artifacts_dir, self.exports_dir,
                  self.templates_dir, self.root / "logs"):
            d.mkdir(parents=True, exist_ok=True)


settings = Settings()
settings.ensure_dirs()


# --- settings that are safe to expose/override from the UI --------------------
OVERRIDABLE = {
    "daily_dm_cap": int,
    "min_delay_minutes": float,
    "max_delay_minutes": float,
    "dry_run": bool,
    "kill_switch": bool,
    "targets_per_run": int,
    "max_posts_per_hashtag": int,
    "seen_cooldown_days": int,
    "llm_model": str,
    "working_notes": str,
}
