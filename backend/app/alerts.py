"""Alert thresholds from the master spec. Equality is an alert."""

from __future__ import annotations

from typing import Any

DISK_ALERT_PCT = 80.0
TEMP_ALERT_C = 75.0


def alert_reasons(sample: dict[str, Any]) -> list[str]:
    reasons: list[str] = []
    disk = sample.get("disk_used_pct")
    temp = sample.get("cpu_temp_c")
    failed = int(sample.get("failed_sys_units") or 0) + int(sample.get("failed_usr_units") or 0)
    gateway = sample.get("gateway_active")
    if disk is not None and float(disk) >= DISK_ALERT_PCT:
        reasons.append("disk")
    if temp is not None and float(temp) >= TEMP_ALERT_C:
        reasons.append("temp")
    if failed > 0:
        reasons.append("failed_units")
    if gateway is not None and int(gateway) == 0:
        reasons.append("gateway")
    return reasons


def alert_status(sample: dict[str, Any] | None) -> dict[str, Any]:
    if sample is None:
        return {"status": "UNKNOWN", "reasons": []}
    reasons = alert_reasons(sample)
    return {"status": "ALERT" if reasons else "OK", "reasons": reasons}
