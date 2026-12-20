#!/usr/bin/env python3
"""Compile and send the 08:00 morning brief."""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.briefing import run_brief


def main() -> int:
    result = run_brief(dry_run=False)
    print(f"brief items={result['item_count']} telegram={result['telegram'].get('reason')}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
