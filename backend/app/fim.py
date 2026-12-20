"""SHA-256 file integrity checks. Read-only; never writes the watched scripts."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from app.config import BACKEND_ROOT


def load_baseline() -> list[dict[str, str]]:
    path = BACKEND_ROOT / "fixtures" / "fim_baseline.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("FIM baseline must be a list")
    return data


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_fim(targets: list[dict[str, str]] | None = None) -> list[dict[str, object]]:
    results: list[dict[str, object]] = []
    for target in targets if targets is not None else load_baseline():
        path = Path(str(target["path"]))
        expected = str(target["sha256"])
        expected_mode = str(target.get("mode") or "")
        row: dict[str, object] = {
            "name": target.get("name") or path.name,
            "path": str(path),
            "expected_sha256": expected,
            "expected_mode": expected_mode,
            "sha256": None,
            "mode": None,
            "status": "missing",
        }
        if not path.exists():
            results.append(row)
            continue
        if not path.is_file():
            row["status"] = "tampered"
            results.append(row)
            continue
        try:
            current = sha256_file(path)
            mode = format(path.stat().st_mode & 0o777, "o")[-3:]
        except OSError:
            row["status"] = "unreadable"
            results.append(row)
            continue
        row["sha256"] = current
        row["mode"] = mode
        hash_ok = current == expected
        mode_ok = (not expected_mode) or mode == expected_mode
        row["status"] = "ok" if hash_ok and mode_ok else "tampered"
        results.append(row)
    return results
