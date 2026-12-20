"""Slug and action_id guards. Unknown actions are 403. Bad slugs are 400."""

from __future__ import annotations

import re

from fastapi import HTTPException

SLUG_RE = re.compile(r"^[a-z0-9-]+$")
ALLOWLISTED_ACTIONS = ("health-check", "ssh-triage", "perm-audit")


def require_slug(slug: str) -> str:
    if not isinstance(slug, str) or SLUG_RE.fullmatch(slug) is None:
        raise HTTPException(status_code=400, detail="invalid slug")
    return slug


def require_action(action_id: str) -> str:
    if action_id not in ALLOWLISTED_ACTIONS:
        raise HTTPException(status_code=403, detail="action_id is not allowlisted")
    return action_id
