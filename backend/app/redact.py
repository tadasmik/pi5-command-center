"""IP redaction for Screenshot Privacy Mode and REDACT_IPS."""

from __future__ import annotations

import re
from typing import Any

IPV4 = re.compile(
    r"\b(?:(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\.){3}(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\b"
)
IPV6 = re.compile(
    r"(?i)\b(?:[0-9a-f]{1,4}:){1,7}[0-9a-f]{0,4}\b|\b::(?:[0-9a-f]{1,4}:){0,6}[0-9a-f]{1,4}\b"
)
IP_FIELDS = {"ip", "ips", "source_ip"}


def redact_text(value: str) -> str:
    value = IPV4.sub("[redacted]", value)
    value = IPV6.sub("[redacted]", value)
    # Compressed IPv6 can leave a :hextet tail or a second token.
    value = re.sub(r"\[redacted\](?::[0-9a-fA-F]{0,4})+", "[redacted]", value)
    return re.sub(r"(?:\[redacted\]){2,}", "[redacted]", value)


def redact_obj(value: Any, key: str | None = None) -> Any:
    if key in IP_FIELDS:
        if isinstance(value, list):
            return ["[redacted]" if str(item).strip() else item for item in value]
        if isinstance(value, str) and value.strip():
            return "[redacted]"
        return value
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, list):
        return [redact_obj(item) for item in value]
    if isinstance(value, dict):
        return {item_key: redact_obj(item, item_key) for item_key, item in value.items()}
    return value
