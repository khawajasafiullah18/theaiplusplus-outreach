"""SQLite persistence layer.

Single-file database with WAL enabled so the API and a running orchestrator can
read/write concurrently without locking each other out.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterable, Iterator

from .config import settings

_local = threading.local()

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS leads (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    username           TEXT NOT NULL UNIQUE,
    full_name          TEXT,
    profile_url        TEXT,
    city               TEXT,
    source_hashtag     TEXT,
    source_post_url    TEXT,
    bio                TEXT,
    followers          INTEGER,
    posts              INTEGER,
    is_private         INTEGER DEFAULT 0,
    is_verified        INTEGER DEFAULT 0,
    icp_segment        TEXT,
    qualification      TEXT,
    qualification_reason TEXT,
    status             TEXT NOT NULL DEFAULT 'discovered',
    last_contacted_at  TEXT,
    first_seen_at      TEXT NOT NULL,
    last_seen_at       TEXT NOT NULL,
    -- automotive business fields (spec section 4) + checklist evidence
    business_name      TEXT,
    business_category  TEXT,
    website_link       TEXT,
    last_post_at       TEXT,
    has_story          INTEGER,
    replies_comments   INTEGER,
    lead_score         INTEGER DEFAULT 0,
    lead_priority      TEXT,
    checklist_json     TEXT,
    outreach_status    TEXT,
    reply_status       TEXT,
    raw_json           TEXT
);
CREATE INDEX IF NOT EXISTS idx_leads_status ON leads(status);
CREATE INDEX IF NOT EXISTS idx_leads_contacted ON leads(last_contacted_at);

CREATE TABLE IF NOT EXISTS runs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    city          TEXT NOT NULL,
    run_hashtags  TEXT,
    dry_run       INTEGER NOT NULL DEFAULT 1,
    targets       INTEGER NOT NULL DEFAULT 3,
    status        TEXT NOT NULL DEFAULT 'pending',
    sent_count    INTEGER NOT NULL DEFAULT 0,
    skipped_count INTEGER NOT NULL DEFAULT 0,
    failed_count  INTEGER NOT NULL DEFAULT 0,
    error         TEXT,
    started_at    TEXT,
    finished_at   TEXT,
    pacing_until  TEXT,
    pacing_secs   REAL,
    checks_json   TEXT,
    min_delay_minutes REAL,
    max_delay_minutes REAL,
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS run_steps (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id      INTEGER NOT NULL,
    lead_id     INTEGER,
    username    TEXT,
    step        TEXT NOT NULL,
    status      TEXT NOT NULL,
    detail      TEXT,
    screenshot  TEXT,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_steps_run ON run_steps(run_id);

CREATE TABLE IF NOT EXISTS messages (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id      INTEGER,
    lead_id     INTEGER,
    username    TEXT NOT NULL,
    segment     TEXT,
    body        TEXT NOT NULL,
    sent        INTEGER NOT NULL DEFAULT 0,
    sent_at     TEXT,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS templates (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    segment     TEXT NOT NULL,
    name        TEXT NOT NULL,
    body        TEXT NOT NULL,
    weight      INTEGER NOT NULL DEFAULT 1,
    updated_at  TEXT NOT NULL,
    UNIQUE(segment, name)
);

CREATE TABLE IF NOT EXISTS events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id      INTEGER,
    level       TEXT NOT NULL DEFAULT 'info',
    kind        TEXT NOT NULL,
    message     TEXT NOT NULL,
    data        TEXT,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_run ON events(run_id);

-- Operator dashboard sessions. Only the SHA-256 of the cookie token is stored,
-- so a copy of this database cannot be replayed as a login.
CREATE TABLE IF NOT EXISTS sessions (
    token_hash   TEXT PRIMARY KEY,
    username     TEXT NOT NULL,
    created_at   TEXT NOT NULL,
    expires_at   TEXT NOT NULL,
    last_seen_at TEXT,
    ip           TEXT,
    user_agent   TEXT
);
CREATE INDEX IF NOT EXISTS idx_sessions_expires ON sessions(expires_at);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(settings.db_file(), timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def get_conn() -> sqlite3.Connection:
    conn = getattr(_local, "conn", None)
    if conn is None:
        conn = _connect()
        _local.conn = conn
    return conn


@contextmanager
def transaction() -> Iterator[sqlite3.Connection]:
    conn = get_conn()
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


def init_db() -> None:
    conn = get_conn()
    conn.executescript(SCHEMA)
    _migrate(conn)
    _seed_settings(conn)


def _add_columns(conn: sqlite3.Connection, table: str, cols: dict[str, str]) -> None:
    """Add any missing columns to an existing table (idempotent)."""
    existing = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
    for name, decl in cols.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")


def _migrate(conn: sqlite3.Connection) -> None:
    """Idempotent structural migrations for DBs created by older builds."""
    # v3 added runs.pacing_until so the dashboard can say "paused for human
    # pacing" (with a countdown) instead of looking stuck on a pipeline stage.
    _add_columns(conn, "runs", {
        "pacing_until": "TEXT",
        "pacing_secs": "REAL",
        # v4 — per-run checklist and pacing chosen on the Launch page.
        "checks_json": "TEXT",
        "min_delay_minutes": "REAL",
        "max_delay_minutes": "REAL",
    })

    # v4 — automotive lead fields (spec section 4) + checklist evidence and
    # scoring. Added to existing databases so no lead history is lost.
    _add_columns(conn, "leads", {
        "business_name": "TEXT",
        "business_category": "TEXT",
        "website_link": "TEXT",
        "last_post_at": "TEXT",
        "has_story": "INTEGER",
        "replies_comments": "INTEGER",
        "lead_score": "INTEGER DEFAULT 0",
        "lead_priority": "TEXT",
        "checklist_json": "TEXT",
        "outreach_status": "TEXT",
        "reply_status": "TEXT",
    })
    try:
        conn.execute("CREATE INDEX IF NOT EXISTS idx_leads_priority ON leads(lead_priority)")
    except sqlite3.OperationalError:
        pass

    # v1 had templates.segment UNIQUE; v2 needs UNIQUE(segment, name).
    try:
        idx = conn.execute("PRAGMA index_list(templates)").fetchall()
    except sqlite3.OperationalError:
        return
    needs_rebuild = True
    for i in idx:
        if i["unique"]:
            cols = [c["name"] for c in conn.execute(f"PRAGMA index_info('{i['name']}')")]
            if cols == ["segment", "name"]:
                needs_rebuild = False
                break
    if needs_rebuild:
        conn.execute("ALTER TABLE templates RENAME TO templates_old")
        conn.executescript(SCHEMA)
        conn.execute(
            "INSERT OR IGNORE INTO templates(segment, name, body, weight, updated_at) "
            "SELECT segment, name, body, weight, updated_at FROM templates_old"
        )
        conn.execute("DROP TABLE templates_old")


def _seed_settings(conn: sqlite3.Connection) -> None:
    defaults = {
        "daily_dm_cap": settings.daily_dm_cap,
        "min_delay_minutes": settings.min_delay_minutes,
        "max_delay_minutes": settings.max_delay_minutes,
        "dry_run": settings.dry_run,
        "kill_switch": settings.kill_switch,
        "targets_per_run": settings.targets_per_run,
        "max_posts_per_hashtag": settings.max_posts_per_hashtag,
        "seen_cooldown_days": settings.seen_cooldown_days,
        "llm_model": settings.llm_model,
        "working_notes": settings.working_notes,
    }
    ts = now_iso()
    for k, v in defaults.items():
        conn.execute(
            "INSERT INTO settings(key, value, updated_at) VALUES(?,?,?) "
            "ON CONFLICT(key) DO NOTHING",
            (k, json.dumps(v), ts),
        )


# --- generic helpers ---------------------------------------------------------
def query(sql: str, params: Iterable[Any] = ()) -> list[sqlite3.Row]:
    return get_conn().execute(sql, tuple(params)).fetchall()


def query_one(sql: str, params: Iterable[Any] = ()) -> sqlite3.Row | None:
    return get_conn().execute(sql, tuple(params)).fetchone()


def execute(sql: str, params: Iterable[Any] = ()) -> int:
    cur = get_conn().execute(sql, tuple(params))
    return cur.lastrowid or 0


def rows_to_dicts(rows: Iterable[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(r) for r in rows]


# --- settings accessors ------------------------------------------------------
def get_settings() -> dict[str, Any]:
    out: dict[str, Any] = {}
    for r in query("SELECT key, value FROM settings"):
        try:
            out[r["key"]] = json.loads(r["value"])
        except json.JSONDecodeError:
            out[r["key"]] = r["value"]
    return out


def set_setting(key: str, value: Any) -> None:
    execute(
        "INSERT INTO settings(key, value, updated_at) VALUES(?,?,?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
        (key, json.dumps(value), now_iso()),
    )


def runtime_config() -> dict[str, Any]:
    """Env defaults overlaid with DB overrides — what the engine actually uses."""
    base = {
        "daily_dm_cap": settings.daily_dm_cap,
        "min_delay_minutes": settings.min_delay_minutes,
        "max_delay_minutes": settings.max_delay_minutes,
        "dry_run": settings.dry_run,
        "kill_switch": settings.kill_switch,
        "targets_per_run": settings.targets_per_run,
        "max_posts_per_hashtag": settings.max_posts_per_hashtag,
        "seen_cooldown_days": settings.seen_cooldown_days,
        "llm_model": settings.llm_model,
        "working_notes": settings.working_notes,
    }
    base.update(get_settings())
    return base


# --- events ------------------------------------------------------------------
def log_event(kind: str, message: str, run_id: int | None = None,
              level: str = "info", data: dict | None = None) -> int:
    return execute(
        "INSERT INTO events(run_id, level, kind, message, data, created_at) "
        "VALUES(?,?,?,?,?,?)",
        (run_id, level, kind, message,
         json.dumps(data) if data is not None else None, now_iso()),
    )
