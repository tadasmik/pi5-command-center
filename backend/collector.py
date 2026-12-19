#!/usr/bin/env python3
"""Collect host telemetry and SSH auth events into data/command_center.db.

Never writes data/demo.db. Safe to run every five minutes.
"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.config import command_center_db
from app.db import connect, prune, secure_sqlite, utc_now_iso
from app.probes import run, sample_host
from app.sshlog import parse_journal_line


def collect_ssh_events() -> list[dict[str, object]]:
    events: list[dict[str, object]] = []
    seen: set[str] = set()
    commands = (
        ["journalctl", "-u", "ssh", "--since", "30 days ago", "-o", "short-iso", "--no-pager"],
        [
            "journalctl",
            "SYSLOG_IDENTIFIER=sshd",
            "--since",
            "30 days ago",
            "-o",
            "short-iso",
            "--no-pager",
        ],
    )
    for cmd in commands:
        code, out, _err = run(cmd)
        if code not in {0, 1}:
            print(f"ssh journal skipped ({code})", flush=True)
            continue
        for line in out.splitlines():
            parsed = parse_journal_line(line)
            if parsed is None:
                continue
            digest = str(parsed["event_hash"])
            if digest in seen:
                continue
            seen.add(digest)
            events.append(parsed)
    return events


def collect_once() -> dict[str, int]:
    path = command_center_db()
    if path.name != "command_center.db":
        raise RuntimeError("collector refused to write a non-live database")
    sample = sample_host()
    sample_row = {"ts_utc": utc_now_iso(), **sample}
    events = collect_ssh_events()
    conn = connect(path)
    try:
        conn.execute(
            """
            INSERT INTO telemetry_samples (
                ts_utc, cpu_temp_c, load_1m, load_5m, load_15m,
                ram_used_mb, ram_total_mb, disk_used_pct, disk_free_gb,
                failed_sys_units, failed_usr_units, gateway_active, anomaly_score
            ) VALUES (
                :ts_utc, :cpu_temp_c, :load_1m, :load_5m, :load_15m,
                :ram_used_mb, :ram_total_mb, :disk_used_pct, :disk_free_gb,
                :failed_sys_units, :failed_usr_units, :gateway_active, :anomaly_score
            )
            """,
            sample_row,
        )
        inserted = 0
        for event in events:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO ssh_events (
                    event_hash, ts_utc, event_type, username, source_ip, source_port, raw_message
                ) VALUES (
                    :event_hash, :ts_utc, :event_type, :username, :source_ip, :source_port, :raw_message
                )
                """,
                event,
            )
            inserted += cur.rowcount if cur.rowcount > 0 else 0
        prune(conn)
        conn.commit()
    finally:
        conn.close()
        secure_sqlite(path)
    return {"telemetry": 1, "ssh_inserted": inserted}


def main() -> int:
    try:
        result = collect_once()
    except Exception as exc:  # noqa: BLE001 — timer must surface a short failure
        print(f"collector failed: {exc.__class__.__name__}", flush=True)
        return 1
    print(
        f"collector ok telemetry={result['telemetry']} ssh_inserted={result['ssh_inserted']}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
