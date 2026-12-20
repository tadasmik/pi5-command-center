"""Read-only OpenClaw status, crons, and token totals."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.fim import check_fim
from app.perms import check_permissions
from app.probes import run

OPENCLAW_ROOT = Path(os.environ.get("OPENCLAW_STATE_DIR", str(Path.home() / ".openclaw")))
STATE_DB = OPENCLAW_ROOT / "state" / "openclaw.sqlite"
CONFIG_PATH = OPENCLAW_ROOT / "openclaw.json"
BUNDLED_SKILLS = Path("/usr/lib/node_modules/openclaw/skills")
PLUGIN_SKILLS = OPENCLAW_ROOT / "plugin-skills"


def _ms_to_iso(value: object) -> str | None:
    if value is None:
        return None
    try:
        millis = int(value)
    except (TypeError, ValueError):
        return None
    if millis <= 0:
        return None
    return datetime.fromtimestamp(millis / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _systemctl_show() -> dict[str, str]:
    _code, out, _err = run(
        [
            "systemctl",
            "--user",
            "show",
            "openclaw-gateway.service",
            "-p",
            "ActiveState",
            "-p",
            "MainPID",
            "-p",
            "NRestarts",
        ]
    )
    fields: dict[str, str] = {}
    for line in out.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            fields[key] = value.strip()
    return fields


def _process_stats(pid: int) -> dict[str, object]:
    if pid <= 0:
        return {"rss_kb": None, "uptime_seconds": None}
    try:
        rss_kb = None
        for line in Path(f"/proc/{pid}/status").read_text(encoding="utf-8").splitlines():
            if line.startswith("VmRSS:"):
                rss_kb = int(line.split()[1])
                break
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
        fields = stat.rsplit(")", 1)[-1].split()
        start_ticks = int(fields[19])
        clk = os.sysconf("SC_CLK_TCK")
        uptime = float(Path("/proc/uptime").read_text(encoding="utf-8").split()[0])
        proc_uptime = max(0, int(uptime - (start_ticks / clk)))
    except (OSError, IndexError, ValueError):
        return {"rss_kb": None, "uptime_seconds": None}
    return {"rss_kb": rss_kb, "uptime_seconds": proc_uptime}


def gateway_status() -> dict[str, object]:
    fields = _systemctl_show()
    try:
        pid = int(fields.get("MainPID") or "0")
    except ValueError:
        pid = 0
    stats = _process_stats(pid)
    state = fields.get("ActiveState") or "unknown"
    return {
        "state": state,
        "pid": pid if pid > 0 else None,
        "rss_kb": stats["rss_kb"],
        "uptime_seconds": stats["uptime_seconds"],
        "restarts": int(fields["NRestarts"]) if str(fields.get("NRestarts") or "").isdigit() else None,
    }


def list_agents() -> list[dict[str, object]]:
    if not CONFIG_PATH.is_file():
        return _agents_from_dirs()
    try:
        config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return _agents_from_dirs()
    entries = (config.get("agents") or {}).get("entries") if isinstance(config, dict) else None
    if not isinstance(entries, dict):
        return _agents_from_dirs()
    agents: list[dict[str, object]] = []
    for agent_id, entry in sorted(entries.items()):
        if not isinstance(entry, dict):
            continue
        identity = entry.get("identity") if isinstance(entry.get("identity"), dict) else {}
        agents.append(
            {
                "id": str(agent_id),
                "name": entry.get("name") or agent_id,
                "workspace": entry.get("workspace"),
                "identity_name": identity.get("name") if isinstance(identity, dict) else None,
            }
        )
    return agents


def _agents_from_dirs() -> list[dict[str, object]]:
    root = OPENCLAW_ROOT / "agents"
    if not root.is_dir():
        return []
    return [
        {"id": path.name, "name": path.name, "workspace": None, "identity_name": None}
        for path in sorted(root.iterdir())
        if path.is_dir()
    ]


def list_skills(agents: list[dict[str, object]]) -> list[dict[str, str]]:
    skills: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()

    def add(name: str, source: str, agent_id: str) -> None:
        key = (name, source, agent_id)
        if not name or key in seen:
            return
        seen.add(key)
        skills.append({"name": name, "source": source, "agent_id": agent_id})

    for agent in agents:
        workspace = agent.get("workspace")
        agent_id = str(agent.get("id") or "")
        if not isinstance(workspace, str) or not workspace:
            continue
        root = Path(workspace) / "skills"
        if not root.is_dir():
            continue
        for path in sorted(root.iterdir()):
            if path.is_dir() and (path / "SKILL.md").is_file():
                add(path.name, "workspace", agent_id)
    if PLUGIN_SKILLS.is_dir():
        for path in sorted(PLUGIN_SKILLS.iterdir()):
            if path.is_dir():
                add(path.name, "plugin", "")
    if BUNDLED_SKILLS.is_dir():
        for path in sorted(BUNDLED_SKILLS.iterdir()):
            if path.is_dir():
                add(path.name, "bundled", "")
    return skills


def _schedule(raw: object) -> dict[str, object]:
    if not isinstance(raw, str) or not raw:
        return {"kind": None, "expr": None, "tz": None, "every_ms": None}
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return {"kind": None, "expr": None, "tz": None, "every_ms": None}
    schedule = payload.get("schedule") if isinstance(payload, dict) else None
    if not isinstance(schedule, dict):
        return {"kind": None, "expr": None, "tz": None, "every_ms": None}
    every = schedule.get("everyMs")
    return {
        "kind": schedule.get("kind"),
        "expr": schedule.get("expr"),
        "tz": schedule.get("tz"),
        "every_ms": int(every) if isinstance(every, int) else None,
    }


def list_crons() -> dict[str, object]:
    if not STATE_DB.is_file():
        return {"available": False, "jobs": [], "error": "cron catalog unavailable"}
    try:
        conn = sqlite3.connect(f"file:{STATE_DB}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error:
        return {"available": False, "jobs": [], "error": "cron catalog unavailable"}
    conn.row_factory = sqlite3.Row
    try:
        jobs = conn.execute(
            """
            SELECT job_id, name, enabled, agent_id, owner_agent_id, job_json
            FROM cron_jobs
            ORDER BY name
            """
        ).fetchall()
        receipts = conn.execute(
            """
            SELECT c.job_id, c.status, c.started_at_ms, c.finished_at_ms
            FROM cron_run_receipts c
            JOIN (
                SELECT job_id, MAX(started_at_ms) AS started_at_ms
                FROM cron_run_receipts
                GROUP BY job_id
            ) latest
              ON c.job_id = latest.job_id AND c.started_at_ms = latest.started_at_ms
            """
        ).fetchall()
    except sqlite3.Error:
        return {"available": False, "jobs": [], "error": "cron catalog unavailable"}
    finally:
        conn.close()
    latest = {row["job_id"]: row for row in receipts}
    result = []
    for job in jobs:
        receipt = latest.get(job["job_id"])
        result.append(
            {
                "id": job["job_id"],
                "name": job["name"],
                "enabled": bool(job["enabled"]),
                "agent_id": job["agent_id"] or job["owner_agent_id"],
                "schedule": _schedule(job["job_json"]),
                "last_status": None if receipt is None else receipt["status"],
                "last_run_utc": None if receipt is None else _ms_to_iso(receipt["started_at_ms"]),
                "last_finished_utc": None if receipt is None else _ms_to_iso(receipt["finished_at_ms"]),
            }
        )
    return {"available": True, "jobs": result}


def _usage_connection(path: Path) -> sqlite3.Connection | None:
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error:
        return None
    conn.row_factory = sqlite3.Row
    return conn


def token_usage(days: int) -> dict[str, object]:
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    cutoff_ms = int(cutoff.timestamp() * 1000)
    by_day: dict[str, dict[str, float]] = {}
    by_model: dict[tuple[str, str], dict[str, float]] = {}
    errors = 0
    root = OPENCLAW_ROOT / "agents"
    databases = sorted(root.glob("*/agent/openclaw-agent.sqlite")) if root.is_dir() else []
    for path in databases:
        conn = _usage_connection(path)
        if conn is None:
            errors += 1
            continue
        try:
            quarters = conn.execute(
                """
                SELECT quarter_time, input, output, cache_read, cache_write, total_tokens, total_cost
                FROM session_usage_quarters
                WHERE quarter_time >= ?
                """,
                (cutoff_ms,),
            ).fetchall()
            models = conn.execute(
                """
                SELECT provider, model, calls, input, output, total_tokens, total_cost
                FROM session_usage_models
                WHERE quarter_time >= ?
                """,
                (cutoff_ms,),
            ).fetchall()
        except sqlite3.Error:
            errors += 1
            continue
        finally:
            conn.close()
        for row in quarters:
            day = datetime.fromtimestamp(int(row["quarter_time"]) / 1000, timezone.utc).strftime("%Y-%m-%d")
            bucket = by_day.setdefault(
                day,
                {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "total_tokens": 0, "total_cost": 0},
            )
            for key in bucket:
                bucket[key] += float(row[key] or 0)
        for row in models:
            key = (str(row["provider"] or ""), str(row["model"] or ""))
            bucket = by_model.setdefault(
                key, {"calls": 0, "input": 0, "output": 0, "total_tokens": 0, "total_cost": 0}
            )
            bucket["calls"] += float(row["calls"] or 0)
            bucket["input"] += float(row["input"] or 0)
            bucket["output"] += float(row["output"] or 0)
            bucket["total_tokens"] += float(row["total_tokens"] or 0)
            bucket["total_cost"] += float(row["total_cost"] or 0)
    days_rows = [
        {"day": day, **{key: round(value, 4) if key == "total_cost" else int(value) for key, value in values.items()}}
        for day, values in sorted(by_day.items())
    ]
    model_rows = [
        {
            "provider": provider,
            "model": model,
            "calls": int(values["calls"]),
            "input": int(values["input"]),
            "output": int(values["output"]),
            "total_tokens": int(values["total_tokens"]),
            "total_cost": round(values["total_cost"], 4),
        }
        for (provider, model), values in sorted(by_model.items(), key=lambda item: item[1]["total_tokens"], reverse=True)
    ]
    totals = {
        "input": sum(row["input"] for row in days_rows),
        "output": sum(row["output"] for row in days_rows),
        "cache_read": sum(row["cache_read"] for row in days_rows),
        "cache_write": sum(row["cache_write"] for row in days_rows),
        "total_tokens": sum(row["total_tokens"] for row in days_rows),
        "total_cost": round(sum(row["total_cost"] for row in days_rows), 4),
    }
    return {
        "days": days,
        "available": errors == 0 or bool(days_rows or model_rows),
        "totals": totals,
        "by_day": days_rows,
        "by_model": model_rows,
    }


def live_status() -> dict[str, object]:
    agents = list_agents()
    fim = check_fim()
    permissions = check_permissions()
    fim_alert = any(item["status"] != "ok" for item in fim)
    perm_alert = any(item["status"] != "ok" for item in permissions)
    gateway = gateway_status()
    return {
        "demo_mode": False,
        "source": "host",
        "gateway": gateway,
        "agents": agents,
        "skills": list_skills(agents),
        "fim": fim,
        "fim_ok": not fim_alert,
        "permissions": permissions,
        "permissions_ok": not perm_alert,
        "status": "ALERT" if fim_alert or perm_alert or gateway.get("state") != "active" else "OK",
    }
