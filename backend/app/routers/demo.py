"""DEMO_MODE toggle. Synthetic reads come from data/demo.db only."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from app.config import demo_mode_enabled, set_demo_mode
from seed_demo import ensure_demo_seeded

router = APIRouter()


class DemoToggle(BaseModel):
    enabled: bool


@router.get("/demo-mode")
def get_demo_mode() -> dict:
    enabled = demo_mode_enabled()
    return {
        "enabled": enabled,
        "database": "demo.db" if enabled else "command_center.db",
    }


@router.post("/demo-mode")
def update_demo_mode(body: DemoToggle) -> dict:
    if body.enabled:
        ensure_demo_seeded()
    set_demo_mode(body.enabled)
    enabled = demo_mode_enabled()
    return {
        "enabled": enabled,
        "database": "demo.db" if enabled else "command_center.db",
    }
