"""Parse sshd journal lines into structured auth events."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone

TS_RE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)"
)
FAILED_INVALID = re.compile(
    r"Failed password for invalid user (\S+) from ([0-9.]+) port (\d+)"
)
INVALID_USER = re.compile(r"Invalid user (\S+) from ([0-9.]+) port (\d+)")
FAILED = re.compile(r"Failed password for (?!invalid user )(\S+) from ([0-9.]+) port (\d+)")
ACCEPTED_PK = re.compile(r"Accepted publickey for (\S+) from ([0-9.]+) port (\d+)")
ACCEPTED_PW = re.compile(r"Accepted password for (\S+) from ([0-9.]+) port (\d+)")


def to_utc_iso(ts: str) -> str:
    raw = ts.strip().replace(" ", "T")
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    if re.search(r"[+-]\d{4}$", raw):
        raw = raw[:-2] + ":" + raw[-2:]
    parsed = datetime.fromisoformat(raw)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_journal_line(line: str) -> dict[str, object] | None:
    text = line.strip()
    if not text:
        return None
    ts_match = TS_RE.match(text)
    if ts_match is None:
        return None
    kind: str | None = None
    groups: tuple[str, ...] | None = None
    for name, pattern in (
        ("invalid_user", FAILED_INVALID),
        ("invalid_user", INVALID_USER),
        ("failed_password", FAILED),
        ("accepted_publickey", ACCEPTED_PK),
        ("accepted_password", ACCEPTED_PW),
    ):
        found = pattern.search(text)
        if found:
            kind = name
            groups = found.groups()
            break
    if kind is None or groups is None:
        return None
    username, source_ip, source_port = groups
    return {
        "event_hash": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "ts_utc": to_utc_iso(ts_match.group("ts")),
        "event_type": kind,
        "username": username,
        "source_ip": source_ip,
        "source_port": int(source_port),
        "raw_message": text[:500],
    }
