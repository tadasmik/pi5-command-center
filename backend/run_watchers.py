#!/usr/bin/env python3
"""Run enabled watchers whose interval has elapsed."""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.engine import run_due_watchers


def main() -> int:
    result = run_due_watchers()
    print(f"watchers ran={result['ran']}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
