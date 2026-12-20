"""Security gates for routes that ship in later milestones.

Path-traversal slugs return 400. The allowlisted runner lives in the OpenClaw router.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.validate import require_slug

router = APIRouter()


class ProjectIn(BaseModel):
    slug: str
    name: str | None = None


@router.get("/studio/projects/{slug:path}")
def get_project(slug: str) -> dict:
    require_slug(slug)
    raise HTTPException(status_code=404, detail="dev studio ships in v0.3")


@router.post("/studio/projects", status_code=501)
def create_project(body: ProjectIn) -> dict:
    require_slug(body.slug)
    raise HTTPException(status_code=501, detail="dev studio ships in v0.3")
