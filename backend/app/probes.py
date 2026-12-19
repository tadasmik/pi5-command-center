"""Read-only host probes. Never shell=True. Never log raw tailscale JSON."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from app.config import BACKEND_ROOT


def run(args: list[str]) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=15,
            shell=False,
            check=False,
        )
    except FileNotFoundError:
        return 127, "", "not found"
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"
    return proc.returncode, proc.stdout or "", proc.stderr or ""


def parse_temp_millic(raw: str) -> float:
    return round(int(raw.strip()) / 1000.0, 1)


def parse_loadavg(text: str) -> tuple[float, float, float]:
    parts = text.split()
    return float(parts[0]), float(parts[1]), float(parts[2])


def parse_meminfo(text: str) -> tuple[int, int]:
    vals: dict[str, int] = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        key = parts[0].rstrip(":")
        if key in {"MemTotal", "MemAvailable"}:
            vals[key] = int(parts[1])
    total_mb = int(vals.get("MemTotal", 0) / 1024)
    avail_mb = int(vals.get("MemAvailable", 0) / 1024)
    return max(total_mb - avail_mb, 0), total_mb


def parse_disk(usage: object) -> tuple[float, float]:
    total = int(getattr(usage, "total"))
    used = int(getattr(usage, "used"))
    free = int(getattr(usage, "free"))
    used_pct = (used / total) * 100 if total else 0.0
    free_gb = free / (1024**3)
    return round(used_pct, 2), round(free_gb, 2)


def count_failed_units(text: str) -> int:
    count = 0
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or "loaded units listed" in stripped or stripped.startswith("UNIT "):
            continue
        if any(token in stripped for token in (".service", ".socket", ".mount", ".timer")):
            count += 1
    return count


def gateway_is_active() -> int:
    _, user_out, _ = run(["systemctl", "--user", "is-active", "openclaw-gateway"])
    if user_out.strip() == "active":
        return 1
    _, sys_out, _ = run(["systemctl", "is-active", "openclaw-gateway"])
    return 1 if sys_out.strip() == "active" else 0


def anomaly_score(
    temp: float | None,
    load_1m: float | None,
    failed_sys: int,
    failed_usr: int,
    gateway: int,
) -> float:
    score = 0.0
    if temp is not None and temp >= 75:
        score += 0.5
    elif temp is not None and temp >= 65:
        score += 0.2
    if load_1m is not None and load_1m >= 4:
        score += 0.2
    if failed_sys + failed_usr > 0:
        score += 0.3
    if gateway == 0:
        score += 0.4
    return round(min(score, 1.0), 3)


def sample_host() -> dict[str, float | int]:
    temp = parse_temp_millic(Path("/sys/class/thermal/thermal_zone0/temp").read_text(encoding="utf-8"))
    load_1m, load_5m, load_15m = parse_loadavg(Path("/proc/loadavg").read_text(encoding="utf-8"))
    ram_used, ram_total = parse_meminfo(Path("/proc/meminfo").read_text(encoding="utf-8"))
    disk_used, disk_free = parse_disk(shutil.disk_usage("/"))
    _, failed_sys_text, _ = run(["systemctl", "--failed", "--no-legend", "--plain", "--no-pager"])
    _, failed_usr_text, _ = run(
        ["systemctl", "--user", "--failed", "--no-legend", "--plain", "--no-pager"]
    )
    failed_sys = count_failed_units(failed_sys_text)
    failed_usr = count_failed_units(failed_usr_text)
    gateway = gateway_is_active()
    return {
        "cpu_temp_c": temp,
        "load_1m": round(load_1m, 3),
        "load_5m": round(load_5m, 3),
        "load_15m": round(load_15m, 3),
        "ram_used_mb": ram_used,
        "ram_total_mb": ram_total,
        "disk_used_pct": disk_used,
        "disk_free_gb": disk_free,
        "failed_sys_units": failed_sys,
        "failed_usr_units": failed_usr,
        "gateway_active": gateway,
        "anomaly_score": anomaly_score(temp, load_1m, failed_sys, failed_usr, gateway),
    }


def _node(node: dict) -> dict:
    ips = node.get("TailscaleIPs") or []
    if not isinstance(ips, list):
        ips = []
    return {
        "host_name": str(node.get("HostName") or ""),
        "dns_name": str(node.get("DNSName") or ""),
        "os": str(node.get("OS") or ""),
        "online": bool(node.get("Online")),
        "relay": str(node.get("Relay") or ""),
        "ips": [str(ip) for ip in ips],
    }


def normalize_tailscale(payload: dict) -> dict:
    peers_raw = payload.get("Peer") or {}
    peers = []
    if isinstance(peers_raw, dict):
        for peer in peers_raw.values():
            if isinstance(peer, dict):
                peers.append(_node(peer))
    self_node = payload.get("Self") if isinstance(payload.get("Self"), dict) else {}
    peers.sort(key=lambda item: item["host_name"])
    return {
        "available": True,
        "backend_state": str(payload.get("BackendState") or "unknown"),
        "source": "tailscale",
        "self": _node(self_node),
        "peers": peers,
    }


def read_tailscale() -> dict:
    code, out, _err = run(["tailscale", "status", "--json"])
    if code != 0 or not out.strip():
        return {
            "available": False,
            "backend_state": "unavailable",
            "source": "tailscale",
            "self": None,
            "peers": [],
            "error": "tailscale status failed",
        }
    try:
        payload = json.loads(out)
    except json.JSONDecodeError:
        return {
            "available": False,
            "backend_state": "unavailable",
            "source": "tailscale",
            "self": None,
            "peers": [],
            "error": "tailscale status returned invalid JSON",
        }
    if not isinstance(payload, dict):
        return {
            "available": False,
            "backend_state": "unavailable",
            "source": "tailscale",
            "self": None,
            "peers": [],
            "error": "tailscale status returned invalid JSON",
        }
    return normalize_tailscale(payload)


def read_services() -> dict:
    units = (
        ("openclaw-gateway", ["systemctl", "--user", "is-active", "openclaw-gateway"]),
        ("tailscaled", ["systemctl", "is-active", "tailscaled"]),
        ("ssh", ["systemctl", "is-active", "ssh"]),
    )
    services = []
    for name, cmd in units:
        _code, out, _err = run(cmd)
        state = out.strip() or "unknown"
        services.append({"name": name, "state": state})
    _code, usage, _err = run(["journalctl", "--disk-usage", "--no-pager"])
    journal = usage.strip() or "journal disk usage unavailable"
    return {"source": "host", "services": services, "journal_disk_usage": journal}


def load_demo_fixture() -> dict:
    path = BACKEND_ROOT / "fixtures" / "demo_tailscale.json"
    return json.loads(path.read_text(encoding="utf-8"))
