"""Read-only 700/600 permission drift check."""

from __future__ import annotations

import os
from pathlib import Path

from app.config import PROJECT_ROOT


def default_expectations() -> list[tuple[Path, int]]:
    home = Path(os.environ.get("HOME", "/home/openclaw-pi"))
    openclaw = home / ".openclaw"
    expectations = [
        (home / "bin", 0o700),
        (home / "bin" / "pi-health-check.sh", 0o700),
        (home / "bin" / "ssh-log-triage.sh", 0o700),
        (openclaw, 0o700),
        (openclaw / "openclaw.json", 0o600),
        (openclaw / "state" / "openclaw.sqlite", 0o600),
        (PROJECT_ROOT / ".env", 0o600),
        (PROJECT_ROOT / "data", 0o700),
        (PROJECT_ROOT / "data" / "command_center.db", 0o600),
        (PROJECT_ROOT / "data" / "demo.db", 0o600),
    ]
    agents = openclaw / "agents"
    if agents.is_dir():
        expectations.extend(
            (path, 0o600) for path in sorted(agents.glob("*/agent/openclaw-agent.sqlite"))
        )
    return expectations


def check_permissions(
    expectations: list[tuple[Path, int]] | None = None,
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for path, expected in expectations if expectations is not None else default_expectations():
        expected_mode = format(expected, "o")[-3:]
        row: dict[str, object] = {
            "path": str(path),
            "expected_mode": expected_mode,
            "mode": None,
            "status": "missing",
        }
        if not path.exists():
            rows.append(row)
            continue
        try:
            mode = format(path.stat().st_mode & 0o777, "o")[-3:]
        except OSError:
            row["status"] = "unreadable"
            rows.append(row)
            continue
        row["mode"] = mode
        row["status"] = "ok" if mode == expected_mode else "drift"
        rows.append(row)
    return rows


def format_permission_report(rows: list[dict[str, object]]) -> str:
    drift = [row for row in rows if row["status"] != "ok"]
    status = "OK" if not drift else "DRIFT"
    lines = [f"perm-audit [{status}]", f"checked={len(rows)} drift={len(drift)}"]
    for row in rows:
        lines.append(
            f"- {row['status']} mode={row['mode'] or '-'} expected={row['expected_mode']} {row['path']}"
        )
    return "\n".join(lines) + "\n"
