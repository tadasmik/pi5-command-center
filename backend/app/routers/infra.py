"""Tab 1: Infra & SOC."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Query

from app.alerts import DISK_ALERT_PCT, TEMP_ALERT_C, alert_status
from app.config import demo_mode_enabled, redact_ips_default
from app.db import active_db_path, connect
from app.probes import load_demo_fixture, read_services, read_tailscale
from app.redact import redact_obj
from app.series import downsample

router = APIRouter()

RANGES = {"24h": timedelta(hours=24), "7d": timedelta(days=7), "30d": timedelta(days=30)}
SSH_TYPES = {
    "all",
    "invalid_user",
    "failed_password",
    "accepted_publickey",
    "accepted_password",
}


def _kpis(sample: dict | None) -> dict | None:
    if sample is None:
        return None
    total = sample.get("ram_total_mb") or 0
    used = sample.get("ram_used_mb") or 0
    ram_pct = round((used / total) * 100, 1) if total else None
    gateway = sample.get("gateway_active")
    return {
        "ts_utc": sample.get("ts_utc"),
        "cpu_temp_c": sample.get("cpu_temp_c"),
        "load_1m": sample.get("load_1m"),
        "load_5m": sample.get("load_5m"),
        "load_15m": sample.get("load_15m"),
        "ram_used_mb": sample.get("ram_used_mb"),
        "ram_total_mb": sample.get("ram_total_mb"),
        "ram_used_pct": ram_pct,
        "disk_used_pct": sample.get("disk_used_pct"),
        "disk_free_gb": sample.get("disk_free_gb"),
        "failed_sys_units": int(sample.get("failed_sys_units") or 0),
        "failed_usr_units": int(sample.get("failed_usr_units") or 0),
        "gateway_active": None if gateway is None else bool(int(gateway)),
        "anomaly_score": sample.get("anomaly_score"),
    }


def _maybe_redact(payload: dict, redact: bool) -> dict:
    if redact or redact_ips_default():
        return redact_obj(payload)
    return payload


@router.get("/summary")
def summary() -> dict:
    conn = connect(active_db_path())
    try:
        row = conn.execute(
            "SELECT * FROM telemetry_samples ORDER BY ts_utc DESC, id DESC LIMIT 1"
        ).fetchone()
        sample = dict(row) if row else None
    finally:
        conn.close()
    status = alert_status(sample)
    return {
        "status": status["status"],
        "reasons": status["reasons"],
        "demo_mode": demo_mode_enabled(),
        "database": "demo.db" if demo_mode_enabled() else "command_center.db",
        "thresholds": {"disk_used_pct": DISK_ALERT_PCT, "cpu_temp_c": TEMP_ALERT_C},
        "kpis": _kpis(sample),
    }


@router.get("/telemetry")
def telemetry(range: str = Query(default="24h", alias="range")) -> dict:
    window = RANGES.get(range)
    if window is None:
        raise HTTPException(status_code=400, detail="range must be 24h, 7d, or 30d")
    cutoff = (datetime.now(timezone.utc) - window).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn = connect(active_db_path())
    try:
        rows = [
            dict(row)
            for row in conn.execute(
                """
                SELECT ts_utc, cpu_temp_c, load_1m, load_5m, load_15m,
                       ram_used_mb, ram_total_mb, disk_used_pct, disk_free_gb, anomaly_score
                FROM telemetry_samples
                WHERE ts_utc >= ?
                ORDER BY ts_utc ASC
                """,
                (cutoff,),
            ).fetchall()
        ]
    finally:
        conn.close()
    points, reduced = downsample(rows)
    return {
        "range": range,
        "demo_mode": demo_mode_enabled(),
        "downsampled": reduced,
        "point_count": len(points),
        "points": points,
    }


@router.get("/ssh-events")
def ssh_events(
    hours: int = Query(default=24, ge=1, le=720),
    type: str = Query(default="all"),
    redact: bool = Query(default=False),
) -> dict:
    if type not in SSH_TYPES:
        raise HTTPException(status_code=400, detail="invalid ssh event type")
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    params: list[object] = [cutoff]
    clause = ""
    if type != "all":
        clause = " AND event_type = ?"
        params.append(type)
    conn = connect(active_db_path())
    try:
        rows = [
            dict(row)
            for row in conn.execute(
                f"""
                SELECT ts_utc, event_type, username, source_ip, source_port, raw_message
                FROM ssh_events
                WHERE ts_utc >= ?{clause}
                ORDER BY ts_utc DESC
                LIMIT 500
                """,
                params,
            ).fetchall()
        ]
    finally:
        conn.close()
    payload = {
        "hours": hours,
        "type": type,
        "demo_mode": demo_mode_enabled(),
        "redacted": redact or redact_ips_default(),
        "events": rows,
    }
    return _maybe_redact(payload, redact)


@router.get("/tailscale")
def tailscale(redact: bool = Query(default=False)) -> dict:
    if demo_mode_enabled():
        payload = dict(load_demo_fixture()["tailscale"])
        payload["demo_mode"] = True
    else:
        payload = read_tailscale()
        payload["demo_mode"] = False
    payload["redacted"] = redact or redact_ips_default()
    return _maybe_redact(payload, redact)


@router.get("/services")
def services() -> dict:
    if demo_mode_enabled():
        payload = dict(load_demo_fixture()["services"])
        payload["demo_mode"] = True
        return payload
    payload = read_services()
    payload["demo_mode"] = False
    return payload
