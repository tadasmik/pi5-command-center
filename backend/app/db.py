"""SQLite helpers. WAL + synchronous=NORMAL for microSD endurance."""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.config import command_center_db, demo_db, demo_mode_enabled

SCHEMA = """
CREATE TABLE IF NOT EXISTS telemetry_samples (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_utc TEXT NOT NULL,
    cpu_temp_c REAL,
    load_1m REAL,
    load_5m REAL,
    load_15m REAL,
    ram_used_mb INTEGER,
    ram_total_mb INTEGER,
    disk_used_pct REAL,
    disk_free_gb REAL,
    failed_sys_units INTEGER,
    failed_usr_units INTEGER,
    gateway_active INTEGER,
    anomaly_score REAL
);
CREATE INDEX IF NOT EXISTS idx_telemetry_ts ON telemetry_samples(ts_utc);

CREATE TABLE IF NOT EXISTS ssh_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_hash TEXT UNIQUE NOT NULL,
    ts_utc TEXT NOT NULL,
    event_type TEXT NOT NULL,
    username TEXT,
    source_ip TEXT,
    source_port INTEGER,
    raw_message TEXT
);
CREATE INDEX IF NOT EXISTS idx_ssh_ts ON ssh_events(ts_utc);

CREATE TABLE IF NOT EXISTS action_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    action_id TEXT NOT NULL,
    triggered_by TEXT DEFAULT 'ui',
    ts_utc TEXT NOT NULL,
    exit_code INTEGER,
    duration_ms INTEGER,
    output_text TEXT
);

CREATE TABLE IF NOT EXISTS dev_projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    repo_path TEXT,
    status TEXT,
    preview_port INTEGER,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS watchers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    watcher_type TEXT NOT NULL,
    config_json TEXT,
    interval_minutes INTEGER,
    enabled INTEGER DEFAULT 1,
    last_run_utc TEXT,
    last_status TEXT
);

CREATE TABLE IF NOT EXISTS watcher_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    watcher_id INTEGER,
    item_key TEXT UNIQUE NOT NULL,
    title TEXT,
    summary TEXT,
    url TEXT,
    category TEXT,
    status TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS inbox_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT,
    tags TEXT,
    content TEXT,
    pinned INTEGER DEFAULT 0,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id INTEGER,
    company TEXT NOT NULL,
    role TEXT NOT NULL,
    url TEXT,
    resume_track TEXT,
    applied_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Applied',
    follow_up_at TEXT,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS uptime_states (
    state_key TEXT PRIMARY KEY,
    state TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def secure_sqlite(path: Path) -> None:
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(f"{path}{suffix}")
        if candidate.exists():
            os.chmod(candidate, 0o600)


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.executescript(SCHEMA)
    _migrate(conn)
    conn.commit()
    secure_sqlite(path)
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    alters = (
        ("watchers", "delivery_mode", "TEXT DEFAULT 'digest'"),
        ("watcher_items", "track", "TEXT"),
        ("watcher_items", "lane", "TEXT"),
        ("watcher_items", "score", "INTEGER"),
        ("watcher_items", "filter_reason", "TEXT"),
        ("watcher_items", "briefed_at", "TEXT"),
        ("watcher_items", "posted_at", "TEXT"),
    )
    for table, column, typedef in alters:
        existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        if column not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {typedef}")


def active_db_path() -> Path:
    return demo_db() if demo_mode_enabled() else command_center_db()


def utc_now_iso(now: datetime | None = None) -> str:
    current = now or datetime.now(timezone.utc)
    return current.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def prune(conn: sqlite3.Connection, *, days: int = 30, now: datetime | None = None) -> None:
    current = now or datetime.now(timezone.utc)
    cutoff = (current.astimezone(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute("DELETE FROM telemetry_samples WHERE ts_utc < ?", (cutoff,))
    conn.execute("DELETE FROM ssh_events WHERE ts_utc < ?", (cutoff,))
