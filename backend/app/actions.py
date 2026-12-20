"""Strict allowlist runner. action_id selects a fixed argv; it is never executed."""

from __future__ import annotations

import os
import subprocess
import sys
import time

from app.config import BACKEND_ROOT, demo_mode_enabled
from app.db import active_db_path, connect, secure_sqlite, utc_now_iso
from app.validate import ALLOWLISTED_ACTIONS

COMMANDS: dict[str, tuple[str, ...]] = {
    "health-check": ("/home/openclaw-pi/bin/pi-health-check.sh",),
    "ssh-triage": ("/home/openclaw-pi/bin/ssh-log-triage.sh",),
    "perm-audit": (sys.executable, "-m", "app.permaudit"),
}

DEMO_OUTPUT = {
    "health-check": "=== Pi 5 Health Check [OK] ===\nDEMO MODE synthetic health summary.\n",
    "ssh-triage": (
        "=== SSH Log Triage (demo) ===\n"
        "Accepted publickey logins: 7\n"
        "Failed / suspicious auth events: 44\n"
    ),
    "perm-audit": "perm-audit [OK]\nchecked=4 drift=0\nDEMO MODE synthetic permission audit.\n",
}


class NotAllowlisted(Exception):
    """Raised when action_id is not an exact allowlist key."""


def execute_argv(argv: tuple[str, ...]) -> tuple[int, str, int]:
    if not isinstance(argv, tuple) or argv not in COMMANDS.values():
        raise NotAllowlisted("refusing argv that is not a hardcoded command")
    env = os.environ.copy()
    env["PYTHONPATH"] = str(BACKEND_ROOT)
    started = time.perf_counter()
    try:
        proc = subprocess.run(
            list(argv),
            capture_output=True,
            text=True,
            timeout=15,
            shell=False,
            check=False,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout or ""
        if isinstance(stdout, bytes):
            stdout = stdout.decode("utf-8", "replace")
        duration = int((time.perf_counter() - started) * 1000)
        return 124, _clip(stdout), duration
    duration = int((time.perf_counter() - started) * 1000)
    output = proc.stdout or ""
    if proc.stderr:
        output = f"{output}\n{proc.stderr}" if output else proc.stderr
    return proc.returncode, _clip(output), duration


def _clip(text: str) -> str:
    if len(text) <= 8000:
        return text
    return text[-8000:]


def _insert_run(
    action_id: str,
    triggered_by: str,
    exit_code: int,
    duration_ms: int,
    output_text: str,
) -> None:
    path = active_db_path()
    conn = connect(path)
    try:
        conn.execute(
            """
            INSERT INTO action_runs (action_id, triggered_by, ts_utc, exit_code, duration_ms, output_text)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (action_id, triggered_by, utc_now_iso(), exit_code, duration_ms, output_text),
        )
        conn.commit()
    finally:
        conn.close()
        secure_sqlite(path)


def run_allowlisted(
    action_id: str,
    triggered_by: str,
    *,
    executor=None,
) -> dict[str, object]:
    if action_id not in ALLOWLISTED_ACTIONS or action_id not in COMMANDS:
        raise NotAllowlisted(action_id)
    if demo_mode_enabled():
        output = DEMO_OUTPUT[action_id]
        _insert_run(action_id, triggered_by, 0, 1, output)
        return {
            "action_id": action_id,
            "triggered_by": triggered_by,
            "exit_code": 0,
            "duration_ms": 1,
            "output_text": output,
            "demo_mode": True,
        }
    argv = COMMANDS[action_id]
    runner = execute_argv if executor is None else executor
    exit_code, output, duration_ms = runner(argv)
    _insert_run(action_id, triggered_by, exit_code, duration_ms, output)
    return {
        "action_id": action_id,
        "triggered_by": triggered_by,
        "exit_code": exit_code,
        "duration_ms": duration_ms,
        "output_text": output,
        "demo_mode": False,
    }
