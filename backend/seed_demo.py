#!/usr/bin/env python3
"""Build an isolated demo database at data/demo.db.

Refuses to touch data/command_center.db.
"""

from __future__ import annotations

import math
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.config import command_center_db, demo_db
from app.db import connect, secure_sqlite, utc_now_iso
from app.probes import anomaly_score

SPIKE_C = 76.4


def _iso(moment: datetime) -> str:
    return utc_now_iso(moment)


def seed(conn, now: datetime | None = None) -> None:
    current = now or datetime.now(timezone.utc)
    rng = random.Random(501)
    start = current - timedelta(days=7)
    step = timedelta(minutes=5)
    total = int((current - start) / step)
    spike_start = current - timedelta(hours=6)
    spike_end = spike_start + timedelta(minutes=30)
    rows = []
    for index in range(total + 1):
        moment = start + (step * index)
        hour = moment.hour + (moment.minute / 60)
        progress = index / max(total, 1)
        temp = 49 + (4.5 * math.sin(((hour - 8) / 24) * 2 * math.pi)) + rng.uniform(-0.3, 0.3)
        if spike_start <= moment <= spike_end:
            temp = SPIKE_C
        load_1m = max(0.05, 0.32 + (0.22 * math.sin((hour / 24) * 2 * math.pi)) + rng.uniform(0, 0.08))
        load_5m = max(0.05, load_1m * 0.92)
        load_15m = max(0.05, load_1m * 0.8)
        disk_used = round(41 + (progress * 6.2), 2)
        disk_free = round(38 - (progress * 4.5), 2)
        ram_total = 7943
        ram_used = int(2700 + (380 * math.sin((hour / 24) * 2 * math.pi)) + rng.randint(0, 40))
        failed_sys = 0
        failed_usr = 0
        gateway = 1
        rows.append(
            (
                _iso(moment),
                round(temp, 2),
                round(load_1m, 3),
                round(load_5m, 3),
                round(load_15m, 3),
                ram_used,
                ram_total,
                disk_used,
                disk_free,
                failed_sys,
                failed_usr,
                gateway,
                anomaly_score(temp, load_1m, failed_sys, failed_usr, gateway),
            )
        )
    conn.executemany(
        """
        INSERT INTO telemetry_samples (
            ts_utc, cpu_temp_c, load_1m, load_5m, load_15m,
            ram_used_mb, ram_total_mb, disk_used_pct, disk_free_gb,
            failed_sys_units, failed_usr_units, gateway_active, anomaly_score
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )

    ssh_rows = []
    wave_start = current - timedelta(hours=18)
    probes = ("admin", "root", "pi", "oracle", "ubnt", "test")
    for offset in range(36):
        moment = wave_start + timedelta(seconds=25 * offset)
        user = probes[offset % len(probes)]
        ip = f"198.51.100.{20 + (offset % 30)}"
        port = 41000 + offset
        raw = (
            f"{_iso(moment)} pi5-demo sshd[demo]: Invalid user {user} from {ip} port {port}"
        )
        from app.sshlog import parse_journal_line

        parsed = parse_journal_line(raw)
        if parsed:
            ssh_rows.append(parsed)
    for offset in range(8):
        moment = wave_start + timedelta(minutes=2, seconds=10 * offset)
        ip = f"198.51.100.{80 + offset}"
        port = 42000 + offset
        raw = (
            f"{_iso(moment)} pi5-demo sshd[demo]: Failed password for admin "
            f"from {ip} port {port}"
        )
        parsed = parse_journal_line(raw)
        if parsed:
            ssh_rows.append(parsed)
    for day in range(7):
        moment = current - timedelta(days=day, hours=2)
        port = 51000 + day
        raw = (
            f"{_iso(moment)} pi5-demo sshd[demo]: Accepted publickey for operator "
            f"from 203.0.113.10 port {port} ssh2: ED25519"
        )
        parsed = parse_journal_line(raw)
        if parsed:
            ssh_rows.append(parsed)
    for event in ssh_rows:
        conn.execute(
            """
            INSERT OR IGNORE INTO ssh_events (
                event_hash, ts_utc, event_type, username, source_ip, source_port, raw_message
            ) VALUES (
                :event_hash, :ts_utc, :event_type, :username, :source_ip, :source_port, :raw_message
            )
            """,
            event,
        )

    runs = (
        ("health-check", "ui", 0, 120, "ok: synthetic health summary"),
        ("ssh-triage", "ui", 0, 85, "ok: synthetic auth timeline"),
        ("perm-audit", "scheduler", 0, 40, "ok: synthetic permission check"),
    )
    for index, (action_id, triggered_by, exit_code, duration_ms, output_text) in enumerate(runs):
        conn.execute(
            """
            INSERT INTO action_runs (action_id, triggered_by, ts_utc, exit_code, duration_ms, output_text)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (action_id, triggered_by, _iso(current - timedelta(hours=index + 1)), exit_code, duration_ms, output_text),
        )

    watcher_specs = (
        ("CISA KEV", "cisa_kev", 60),
        ("ATS Job Radar", "ats_jobs", 180),
    )
    watcher_ids = []
    for name, watcher_type, interval in watcher_specs:
        cur = conn.execute(
            """
            INSERT INTO watchers (
                name, watcher_type, config_json, interval_minutes, enabled, last_run_utc, last_status
            ) VALUES (?, ?, ?, ?, 1, ?, ?)
            """,
            (name, watcher_type, "{}", interval, _iso(current - timedelta(minutes=15)), "ok"),
        )
        watcher_ids.append(cur.lastrowid)

    items = (
        (
            watcher_ids[0],
            "demo-kev-001",
            "DEMO-KEV-001 synthetic appliance auth bypass",
            "Synthetic KEV catalog hit for screenshots. Not a live advisory.",
            "https://www.cisa.gov/known-exploited-vulnerabilities-catalog",
            "cisa_kev",
        ),
        (
            watcher_ids[1],
            "demo-ats-001",
            "Platform Engineer (demo)",
            "Synthetic ATS hit for screenshots. Not a live posting.",
            "https://example.com/jobs/platform-engineer",
            "ats_job",
        ),
    )
    for watcher_id, item_key, title, summary, url, category in items:
        conn.execute(
            """
            INSERT INTO watcher_items (
                watcher_id, item_key, title, summary, url, category, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'new', ?)
            """,
            (watcher_id, item_key, title, summary, url, category, _iso(current - timedelta(hours=5))),
        )
    conn.execute(
        """
        INSERT INTO inbox_notes (source, tags, content, pinned, created_at)
        VALUES (?, ?, ?, 1, ?)
        """,
        (
            "demo",
            "demo,inbox",
            "Synthetic inbox note for DEMO MODE screenshots. Not a live message.",
            _iso(current - timedelta(hours=3)),
        ),
    )


def _assert_isolated(path: Path) -> None:
    if path.resolve() == command_center_db().resolve():
        raise RuntimeError("refusing to seed the live command_center database")


def ensure_demo_seeded() -> Path:
    path = demo_db()
    _assert_isolated(path)
    conn = connect(path)
    try:
        count = conn.execute("SELECT COUNT(*) AS n FROM telemetry_samples").fetchone()["n"]
        if count == 0:
            seed(conn)
            conn.commit()
    finally:
        conn.close()
        secure_sqlite(path)
    return path


def seed_database(path: Path | None = None, *, reset: bool = False) -> Path:
    target = path or demo_db()
    _assert_isolated(target)
    if reset:
        for suffix in ("", "-wal", "-shm"):
            candidate = Path(f"{target}{suffix}")
            if candidate.exists():
                candidate.unlink()
    conn = connect(target)
    try:
        if reset:
            seed(conn)
        else:
            count = conn.execute("SELECT COUNT(*) AS n FROM telemetry_samples").fetchone()["n"]
            if count == 0:
                seed(conn)
        conn.commit()
    finally:
        conn.close()
        secure_sqlite(target)
    return target


def main() -> int:
    path = seed_database(reset=True)
    print(f"seeded {path.name}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
