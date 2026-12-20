"""Combined morning brief. dry_run previews without marking items or sending Telegram."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.config import demo_mode_enabled
from app.db import active_db_path, connect, secure_sqlite, utc_now_iso
from app.engine import ensure_default_watchers, send_telegram


def _health_lines(conn) -> list[str]:
    sample = conn.execute(
        "SELECT * FROM telemetry_samples ORDER BY ts_utc DESC, id DESC LIMIT 1"
    ).fetchone()
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ssh_count = conn.execute("SELECT COUNT(*) AS n FROM ssh_events WHERE ts_utc >= ?", (cutoff,)).fetchone()["n"]
    states = conn.execute("SELECT state_key, state FROM uptime_states ORDER BY state_key").fetchall()
    lines = ["## Pi 5 health"]
    if sample is None:
        lines.append("- No telemetry sample yet.")
    else:
        lines.append(
            f"- CPU {sample['cpu_temp_c']}C · RAM {sample['ram_used_mb']}/{sample['ram_total_mb']} MB · disk {sample['disk_used_pct']}%"
        )
    lines.append(f"- SSH auth events in 24h: {ssh_count}")
    if states:
        lines.append("- Uptime: " + ", ".join(f"{row['state_key']}={row['state']}" for row in states))
    else:
        lines.append("- Uptime: no stored states yet.")
    return lines


def compile_brief(conn) -> tuple[str, list[int]]:
    lines = ["# Morning brief", "", f"Generated {utc_now_iso()}", ""]
    lines.extend(_health_lines(conn))
    lines.append("")
    jobs = conn.execute(
        """
        SELECT id, title, summary, url, track, lane, score
        FROM watcher_items
        WHERE category = 'job' AND status != 'filtered' AND briefed_at IS NULL
        ORDER BY score DESC, id DESC
        """
    ).fetchall()
    lines.append("## Job radar")
    if not jobs:
        lines.append("- No new matches.")
    grouped: dict[str, list] = {}
    ids = []
    for job in jobs:
        ids.append(int(job["id"]))
        key = f"{job['track'] or 'other'} / {job['lane'] or 'entry'}"
        grouped.setdefault(key, []).append(job)
    for key, rows in grouped.items():
        lines.append(f"### {key}")
        for row in rows:
            lines.append(f"- [{row['score']}] {row['title']} — {row['summary']}")
            if row["url"]:
                lines.append(f"  - {row['url']}")
    others = conn.execute(
        """
        SELECT id, title, summary, url, category
        FROM watcher_items
        WHERE category IN ('kev', 'custom', 'uptime') AND status != 'filtered' AND briefed_at IS NULL
        ORDER BY id DESC
        """
    ).fetchall()
    lines.extend(["", "## Watchers"])
    if not others:
        lines.append("- No new KEV, custom, or uptime items.")
    for row in others:
        ids.append(int(row["id"]))
        lines.append(f"- ({row['category']}) {row['title']}")
        if row["url"]:
            lines.append(f"  - {row['url']}")
    if demo_mode_enabled():
        lines.extend(["", "_DEMO MODE preview. Nothing was sent._"])
    return "\n".join(lines).strip() + "\n", ids


def run_brief(*, dry_run: bool = False) -> dict:
    ensure_default_watchers()
    path = active_db_path()
    conn = connect(path)
    try:
        text, ids = compile_brief(conn)
        sent = {"sent": False, "reason": "dry_run" if dry_run else "skipped"}
        if not dry_run:
            now = utc_now_iso()
            for item_id in ids:
                conn.execute("UPDATE watcher_items SET briefed_at = ? WHERE id = ? AND briefed_at IS NULL", (now, item_id))
            conn.commit()
            sent = send_telegram(text) if not demo_mode_enabled() else {"sent": False, "reason": "demo"}
        return {"dry_run": dry_run, "item_count": len(ids), "markdown": text, "telegram": sent, "demo_mode": demo_mode_enabled()}
    finally:
        conn.close()
        secure_sqlite(path)
