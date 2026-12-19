"""Paths and DEMO_MODE resolution. Does not mutate os.environ."""

from __future__ import annotations

import os
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_ROOT.parent


def data_dir() -> Path:
    override = os.environ.get("PI5_DATA_DIR")
    path = Path(override) if override else PROJECT_ROOT / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def command_center_db() -> Path:
    return data_dir() / "command_center.db"


def demo_db() -> Path:
    return data_dir() / "demo.db"


def demo_flag_path() -> Path:
    return data_dir() / "demo_mode.flag"


def env_file() -> Path:
    return PROJECT_ROOT / ".env"


def dotenv_values() -> dict[str, str]:
    path = env_file()
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def setting(key: str, default: str = "") -> str:
    if key in os.environ:
        return os.environ[key]
    return dotenv_values().get(key, default)


def _truthy(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


def demo_mode_enabled() -> bool:
    flag = demo_flag_path()
    if flag.is_file():
        return _truthy(flag.read_text(encoding="utf-8"))
    return _truthy(setting("DEMO_MODE", "false"))


def set_demo_mode(enabled: bool) -> None:
    flag = demo_flag_path()
    flag.write_text("1\n" if enabled else "0\n", encoding="utf-8")
    os.chmod(flag, 0o600)


def redact_ips_default() -> bool:
    return _truthy(setting("REDACT_IPS", "false"))
