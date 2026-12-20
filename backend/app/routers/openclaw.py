"""Tab 2: OpenClaw Mission Control."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Query

from app.actions import NotAllowlisted, run_allowlisted
from app.config import demo_mode_enabled, redact_ips_default
from app.db import active_db_path, connect
from app.mission import list_crons, live_status, token_usage
from app.redact import redact_obj

router = APIRouter()
TRIGGER_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")


def _demo_status() -> dict:
    now = datetime.now(timezone.utc)
    return {
        "demo_mode": True,
        "source": "demo",
        "status": "OK",
        "gateway": {
            "state": "active",
            "pid": 4242,
            "rss_kb": 186000,
            "uptime_seconds": 86400,
            "restarts": 0,
        },
        "agents": [
            {
                "id": "pi-ops",
                "name": "pi-ops",
                "workspace": "/home/openclaw-pi/.openclaw/workspace",
                "identity_name": "pi-ops",
            },
            {
                "id": "lab-worker",
                "name": "lab-worker",
                "workspace": "/home/openclaw-pi/.openclaw/workspace-lab-worker",
                "identity_name": "lab-worker",
            },
        ],
        "skills": [
            {"name": "pi-security-monitor", "source": "workspace", "agent_id": "pi-ops"},
            {"name": "browser-automation", "source": "plugin", "agent_id": ""},
            {"name": "healthcheck", "source": "bundled", "agent_id": ""},
        ],
        "fim": [
            {
                "name": "pi-health-check.sh",
                "path": "/home/openclaw-pi/bin/pi-health-check.sh",
                "status": "ok",
                "mode": "700",
                "expected_mode": "700",
                "sha256": "481b58ccac4d73f6fe1d392d69665f5c2cf7655dedd498c07d40925511c11cd4",
                "expected_sha256": "481b58ccac4d73f6fe1d392d69665f5c2cf7655dedd498c07d40925511c11cd4",
            },
            {
                "name": "ssh-log-triage.sh",
                "path": "/home/openclaw-pi/bin/ssh-log-triage.sh",
                "status": "ok",
                "mode": "700",
                "expected_mode": "700",
                "sha256": "9be5a181f3b0283de5491cce3a145f3ac3e8f778bc678a03080f701e82a2ad47",
                "expected_sha256": "9be5a181f3b0283de5491cce3a145f3ac3e8f778bc678a03080f701e82a2ad47",
            },
        ],
        "fim_ok": True,
        "permissions": [
            {"path": "/home/openclaw-pi/bin/pi-health-check.sh", "mode": "700", "expected_mode": "700", "status": "ok"},
            {"path": "/home/openclaw-pi/pi5-command-center/.env", "mode": "600", "expected_mode": "600", "status": "ok"},
        ],
        "permissions_ok": True,
        "as_of_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def _demo_crons() -> dict:
    now = datetime.now(timezone.utc)
    last = (now - timedelta(hours=6)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "demo_mode": True,
        "available": True,
        "jobs": [
            {
                "id": "demo-health",
                "name": "Daily Pi health and SSH summary",
                "enabled": True,
                "agent_id": "pi-ops",
                "schedule": {"kind": "cron", "expr": "0 8 * * *", "tz": "America/Chicago", "every_ms": None},
                "last_status": "ok",
                "last_run_utc": last,
                "last_finished_utc": last,
            },
            {
                "id": "demo-dream",
                "name": "Memory Dreaming Promotion",
                "enabled": True,
                "agent_id": "pi-ops",
                "schedule": {"kind": "cron", "expr": "0 3 * * *", "tz": None, "every_ms": None},
                "last_status": "ok",
                "last_run_utc": last,
                "last_finished_utc": last,
            },
        ],
    }


def _demo_tokens(days: int) -> dict:
    today = datetime.now(timezone.utc).date()
    by_day = []
    for offset in range(days - 1, -1, -1):
        day = today - timedelta(days=offset)
        total = 180000 + (offset * 2500)
        by_day.append(
            {
                "day": day.isoformat(),
                "input": int(total * 0.7),
                "output": int(total * 0.3),
                "cache_read": 20000,
                "cache_write": 4000,
                "total_tokens": total,
                "total_cost": round(total / 1_000_000, 4),
            }
        )
    totals = {
        "input": sum(row["input"] for row in by_day),
        "output": sum(row["output"] for row in by_day),
        "cache_read": sum(row["cache_read"] for row in by_day),
        "cache_write": sum(row["cache_write"] for row in by_day),
        "total_tokens": sum(row["total_tokens"] for row in by_day),
        "total_cost": round(sum(row["total_cost"] for row in by_day), 4),
    }
    return {
        "demo_mode": True,
        "days": days,
        "available": True,
        "totals": totals,
        "by_day": by_day,
        "by_model": [
            {
                "provider": "demo",
                "model": "synthetic",
                "calls": days * 4,
                "input": totals["input"],
                "output": totals["output"],
                "total_tokens": totals["total_tokens"],
                "total_cost": totals["total_cost"],
            }
        ],
    }


def _maybe_redact(payload: dict, redact: bool) -> dict:
    payload["redacted"] = bool(redact or redact_ips_default())
    if payload["redacted"]:
        return redact_obj(payload)
    return payload


@router.get("/status")
def status() -> dict:
    if demo_mode_enabled():
        return _demo_status()
    payload = live_status()
    return payload


@router.get("/crons")
def crons() -> dict:
    if demo_mode_enabled():
        return _demo_crons()
    payload = list_crons()
    payload["demo_mode"] = False
    return payload


@router.get("/tokens")
def tokens(days: int = Query(default=7, ge=1, le=30)) -> dict:
    if demo_mode_enabled():
        return _demo_tokens(days)
    payload = token_usage(days)
    payload["demo_mode"] = False
    return payload


@router.get("/runs")
def runs(redact: bool = Query(default=False)) -> dict:
    conn = connect(active_db_path())
    try:
        rows = [
            dict(row)
            for row in conn.execute(
                """
                SELECT id, action_id, triggered_by, ts_utc, exit_code, duration_ms, output_text
                FROM action_runs
                ORDER BY ts_utc DESC, id DESC
                LIMIT 50
                """
            ).fetchall()
        ]
    finally:
        conn.close()
    return _maybe_redact(
        {"demo_mode": demo_mode_enabled(), "runs": rows},
        redact,
    )


@router.post("/run/{action_id}")
def run_action(
    action_id: str,
    triggered_by: str = Query(default="ui"),
    redact: bool = Query(default=False),
) -> dict:
    if TRIGGER_RE.fullmatch(triggered_by) is None:
        raise HTTPException(status_code=400, detail="invalid triggered_by")
    try:
        result = run_allowlisted(action_id, triggered_by)
    except NotAllowlisted:
        raise HTTPException(status_code=403, detail="action_id is not allowlisted") from None
    return _maybe_redact(result, redact)
