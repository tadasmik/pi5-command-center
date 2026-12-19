"""Security gates required before later tabs ship.

Unknown action_id values return 403. Path-traversal slugs return 400.
The allowlisted runner itself is v0.2 and stays unimplemented here.
"""

from __future__ import annotations

import re

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.validate import require_action, require_slug

router = APIRouter()
TRIGGER_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")


class ProjectIn(BaseModel):
    slug: str
    name: str | None = None


@router.post("/openclaw/run/{action_id}")
def run_action(action_id: str, triggered_by: str = "ui") -> dict:
    if TRIGGER_RE.fullmatch(triggered_by) is None:
        raise HTTPException(status_code=400, detail="invalid triggered_by")
    require_action(action_id)
    raise HTTPException(status_code=501, detail="allowlisted runner ships in v0.2")


@router.get("/studio/projects/{slug:path}")
def get_project(slug: str) -> dict:
    require_slug(slug)
    raise HTTPException(status_code=404, detail="dev studio ships in v0.3")


@router.post("/studio/projects", status_code=501)
def create_project(body: ProjectIn) -> dict:
    require_slug(body.slug)
    raise HTTPException(status_code=501, detail="dev studio ships in v0.3")
