"""Tab 4: Automations, job radar, uptime, brief, applications, and inbox."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.ats import PROVIDERS, board_url, parse_jobs
from app.briefing import run_brief
from app.config import demo_mode_enabled
from app.db import active_db_path, connect, secure_sqlite, utc_now_iso
from app.engine import (
    ALLOWED_TYPES,
    ensure_default_watchers,
    fetch_text,
    get_settings,
    run_watcher,
    save_settings,
)
from app.ssrf import SSRFError, assert_public_http_url

router = APIRouter()
APP_STATUSES = {"Applied", "Assessment", "Interview", "Offer", "Closed"}
ITEM_STATUSES = {"new", "read", "saved", "dismissed", "filtered"}


class WatcherIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    watcher_type: str
    config: dict = Field(default_factory=dict)
    interval_minutes: int = Field(default=30, ge=5, le=1440)
    enabled: bool = True
    delivery_mode: str = "digest"


class WatcherPatch(BaseModel):
    name: str | None = None
    config: dict | None = None
    interval_minutes: int | None = Field(default=None, ge=5, le=1440)
    enabled: bool | None = None
    delivery_mode: str | None = None


class BoardIn(BaseModel):
    provider: str
    slug: str


class ItemPatch(BaseModel):
    status: str


class ApplicationIn(BaseModel):
    company: str = Field(min_length=1, max_length=120)
    role: str = Field(min_length=1, max_length=160)
    url: str | None = None
    resume_track: str | None = None
    status: str = "Applied"
    notes: str | None = None


class ApplicationPatch(BaseModel):
    company: str | None = None
    role: str | None = None
    url: str | None = None
    resume_track: str | None = None
    status: str | None = None
    notes: str | None = None


class NoteIn(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    source: str = "ui"
    tags: str = ""
    pinned: bool = False


class NotePatch(BaseModel):
    content: str | None = None
    tags: str | None = None
    pinned: bool | None = None


class SettingsIn(BaseModel):
    immediate_threshold: int | None = Field(default=None, ge=0, le=100)
    quiet_start: str | None = None
    quiet_end: str | None = None


def _conn():
    return connect(active_db_path())


def _check_watcher(body: WatcherIn | WatcherPatch, current_type: str | None = None) -> None:
    watcher_type = getattr(body, "watcher_type", None) or current_type
    if watcher_type not in ALLOWED_TYPES:
        raise HTTPException(status_code=400, detail="invalid watcher type")
    delivery = getattr(body, "delivery_mode", None)
    if delivery is not None and delivery not in {"immediate", "digest"}:
        raise HTTPException(status_code=400, detail="invalid delivery_mode")
    config = getattr(body, "config", None)
    if watcher_type == "custom_url" and isinstance(config, dict) and config.get("url"):
        try:
            assert_public_http_url(str(config["url"]))
        except SSRFError as exc:
            raise HTTPException(status_code=400, detail="blocked url") from exc


def _watcher_dict(row) -> dict:
    config = {}
    try:
        parsed = json.loads(row["config_json"] or "{}")
        if isinstance(parsed, dict):
            config = parsed
    except json.JSONDecodeError:
        config = {}
    return {
        "id": row["id"],
        "name": row["name"],
        "watcher_type": row["watcher_type"],
        "config": config,
        "interval_minutes": row["interval_minutes"],
        "enabled": bool(row["enabled"]),
        "delivery_mode": row["delivery_mode"] or "digest",
        "last_run_utc": row["last_run_utc"],
        "last_status": row["last_status"],
    }


@router.get("/watchers")
def list_watchers() -> dict:
    ensure_default_watchers()
    conn = _conn()
    try:
        rows = conn.execute("SELECT * FROM watchers ORDER BY id").fetchall()
    finally:
        conn.close()
    return {"demo_mode": demo_mode_enabled(), "watchers": [_watcher_dict(row) for row in rows]}


@router.post("/watchers", status_code=201)
def create_watcher(body: WatcherIn) -> dict:
    _check_watcher(body)
    path = active_db_path()
    conn = connect(path)
    try:
        cur = conn.execute(
            """
            INSERT INTO watchers (name, watcher_type, config_json, interval_minutes, enabled, last_status, delivery_mode)
            VALUES (?, ?, ?, ?, ?, 'new', ?)
            """,
            (
                body.name,
                body.watcher_type,
                json.dumps(body.config)[:100000],
                body.interval_minutes,
                1 if body.enabled else 0,
                body.delivery_mode,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM watchers WHERE id = ?", (cur.lastrowid,)).fetchone()
    finally:
        conn.close()
        secure_sqlite(path)
    return _watcher_dict(row)


@router.patch("/watchers/{watcher_id}")
def patch_watcher(watcher_id: int, body: WatcherPatch) -> dict:
    conn = _conn()
    try:
        row = conn.execute("SELECT * FROM watchers WHERE id = ?", (watcher_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="watcher not found")
        _check_watcher(body, row["watcher_type"])
        config = json.loads(row["config_json"] or "{}") if body.config is None else body.config
        conn.execute(
            """
            UPDATE watchers
            SET name = ?, config_json = ?, interval_minutes = ?, enabled = ?, delivery_mode = ?
            WHERE id = ?
            """,
            (
                body.name or row["name"],
                json.dumps(config)[:100000],
                body.interval_minutes or row["interval_minutes"],
                int(row["enabled"] if body.enabled is None else body.enabled),
                body.delivery_mode or row["delivery_mode"] or "digest",
                watcher_id,
            ),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM watchers WHERE id = ?", (watcher_id,)).fetchone()
    finally:
        conn.close()
    return _watcher_dict(updated)


@router.delete("/watchers/{watcher_id}")
def delete_watcher(watcher_id: int) -> dict:
    path = active_db_path()
    conn = connect(path)
    try:
        conn.execute("DELETE FROM watcher_items WHERE watcher_id = ?", (watcher_id,))
        cur = conn.execute("DELETE FROM watchers WHERE id = ?", (watcher_id,))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="watcher not found")
    finally:
        conn.close()
        secure_sqlite(path)
    return {"deleted": watcher_id}


@router.post("/watchers/{watcher_id}/run")
def run_one(watcher_id: int) -> dict:
    result = run_watcher(watcher_id)
    if result.get("error") == "not found":
        raise HTTPException(status_code=404, detail="watcher not found")
    result["demo_mode"] = demo_mode_enabled()
    return result


@router.post("/boards/validate")
def validate_board(body: BoardIn) -> dict:
    if body.provider not in PROVIDERS:
        raise HTTPException(status_code=400, detail="invalid provider")
    try:
        url = board_url(body.provider, body.slug)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid board") from exc
    if demo_mode_enabled():
        if body.slug == "not-a-board":
            return {"ok": False, "jobs": 0, "error": "board not found", "demo_mode": True}
        return {"ok": True, "jobs": 2, "error": None, "demo_mode": True}
    try:
        payload = json.loads(fetch_text(url))
        jobs = parse_jobs(body.provider, body.slug, payload)
    except (SSRFError, httpx.HTTPError, json.JSONDecodeError, ValueError):
        return {"ok": False, "jobs": 0, "error": "board check failed", "demo_mode": False}
    return {"ok": True, "jobs": len(jobs), "error": None, "demo_mode": False}


@router.get("/items")
def list_items(
    watcher_type: str | None = None,
    track: str | None = None,
    lane: str | None = None,
    min_score: int | None = Query(default=None, ge=0, le=100),
    status: str | None = None,
) -> dict:
    clauses = ["1 = 1"]
    params: list[object] = []
    if watcher_type:
        clauses.append("w.watcher_type = ?")
        params.append(watcher_type)
    if track:
        clauses.append("i.track = ?")
        params.append(track)
    if lane:
        clauses.append("i.lane = ?")
        params.append(lane)
    if min_score is not None:
        clauses.append("COALESCE(i.score, 0) >= ?")
        params.append(min_score)
    if status:
        clauses.append("i.status = ?")
        params.append(status)
    conn = _conn()
    try:
        rows = conn.execute(
            f"""
            SELECT i.*, w.watcher_type, w.name AS watcher_name
            FROM watcher_items i
            JOIN watchers w ON w.id = i.watcher_id
            WHERE {' AND '.join(clauses)}
            ORDER BY i.id DESC
            LIMIT 200
            """,
            params,
        ).fetchall()
    finally:
        conn.close()
    return {"demo_mode": demo_mode_enabled(), "items": [dict(row) for row in rows]}


@router.patch("/items/{item_id}")
def patch_item(item_id: int, body: ItemPatch) -> dict:
    if body.status not in ITEM_STATUSES:
        raise HTTPException(status_code=400, detail="invalid status")
    path = active_db_path()
    conn = connect(path)
    try:
        cur = conn.execute("UPDATE watcher_items SET status = ? WHERE id = ?", (body.status, item_id))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="item not found")
        row = conn.execute("SELECT * FROM watcher_items WHERE id = ?", (item_id,)).fetchone()
    finally:
        conn.close()
        secure_sqlite(path)
    return dict(row)


def _application_dict(row, now: datetime | None = None) -> dict:
    current = now or datetime.now(timezone.utc)
    follow = row["follow_up_at"]
    due = False
    if row["status"] == "Applied" and follow:
        try:
            due_at = datetime.fromisoformat(follow.replace("Z", "+00:00"))
            due = current >= due_at
        except ValueError:
            due = False
    payload = dict(row)
    payload["follow_up_due"] = due
    return payload


@router.get("/applications")
def list_applications() -> dict:
    conn = _conn()
    try:
        rows = conn.execute("SELECT * FROM applications ORDER BY id DESC").fetchall()
    finally:
        conn.close()
    return {"applications": [_application_dict(row) for row in rows]}


@router.post("/applications", status_code=201)
def create_application(body: ApplicationIn) -> dict:
    if body.status not in APP_STATUSES:
        raise HTTPException(status_code=400, detail="invalid status")
    applied = utc_now_iso()
    follow = (datetime.now(timezone.utc) + timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    path = active_db_path()
    conn = connect(path)
    try:
        cur = conn.execute(
            """
            INSERT INTO applications (item_id, company, role, url, resume_track, applied_at, status, follow_up_at, notes)
            VALUES (NULL, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (body.company, body.role, body.url, body.resume_track, applied, body.status, follow, body.notes),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM applications WHERE id = ?", (cur.lastrowid,)).fetchone()
    finally:
        conn.close()
        secure_sqlite(path)
    return _application_dict(row)


@router.post("/applications/from-item/{item_id}", status_code=201)
def apply_from_item(item_id: int) -> dict:
    path = active_db_path()
    conn = connect(path)
    try:
        item = conn.execute("SELECT * FROM watcher_items WHERE id = ?", (item_id,)).fetchone()
        if item is None:
            raise HTTPException(status_code=404, detail="item not found")
        applied = utc_now_iso()
        follow = (datetime.now(timezone.utc) + timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
        company = (item["summary"] or "unknown").split("·")[0].strip()
        cur = conn.execute(
            """
            INSERT INTO applications (item_id, company, role, url, resume_track, applied_at, status, follow_up_at, notes)
            VALUES (?, ?, ?, ?, ?, ?, 'Applied', ?, NULL)
            """,
            (item_id, company or "unknown", item["title"], item["url"], item["track"], applied, follow),
        )
        conn.execute("UPDATE watcher_items SET status = 'saved' WHERE id = ?", (item_id,))
        conn.commit()
        row = conn.execute("SELECT * FROM applications WHERE id = ?", (cur.lastrowid,)).fetchone()
    finally:
        conn.close()
        secure_sqlite(path)
    return _application_dict(row)


@router.patch("/applications/{application_id}")
def patch_application(application_id: int, body: ApplicationPatch) -> dict:
    if body.status is not None and body.status not in APP_STATUSES:
        raise HTTPException(status_code=400, detail="invalid status")
    conn = _conn()
    try:
        row = conn.execute("SELECT * FROM applications WHERE id = ?", (application_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="application not found")
        updated = {
            "company": body.company or row["company"],
            "role": body.role or row["role"],
            "url": row["url"] if body.url is None else body.url,
            "resume_track": row["resume_track"] if body.resume_track is None else body.resume_track,
            "status": body.status or row["status"],
            "notes": row["notes"] if body.notes is None else body.notes,
        }
        conn.execute(
            """
            UPDATE applications
            SET company = ?, role = ?, url = ?, resume_track = ?, status = ?, notes = ?
            WHERE id = ?
            """,
            (*updated.values(), application_id),
        )
        conn.commit()
        fresh = conn.execute("SELECT * FROM applications WHERE id = ?", (application_id,)).fetchone()
    finally:
        conn.close()
    return _application_dict(fresh)


@router.delete("/applications/{application_id}")
def delete_application(application_id: int) -> dict:
    conn = _conn()
    try:
        cur = conn.execute("DELETE FROM applications WHERE id = ?", (application_id,))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="application not found")
    finally:
        conn.close()
    return {"deleted": application_id}


@router.get("/inbox")
def list_notes() -> dict:
    conn = _conn()
    try:
        rows = conn.execute("SELECT * FROM inbox_notes ORDER BY pinned DESC, id DESC").fetchall()
    finally:
        conn.close()
    return {"notes": [dict(row) for row in rows]}


@router.post("/inbox", status_code=201)
def create_note(body: NoteIn) -> dict:
    path = active_db_path()
    conn = connect(path)
    try:
        cur = conn.execute(
            "INSERT INTO inbox_notes (source, tags, content, pinned, created_at) VALUES (?, ?, ?, ?, ?)",
            (body.source[:40], body.tags[:120], body.content, 1 if body.pinned else 0, utc_now_iso()),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM inbox_notes WHERE id = ?", (cur.lastrowid,)).fetchone()
    finally:
        conn.close()
        secure_sqlite(path)
    return dict(row)


@router.patch("/inbox/{note_id}")
def patch_note(note_id: int, body: NotePatch) -> dict:
    conn = _conn()
    try:
        row = conn.execute("SELECT * FROM inbox_notes WHERE id = ?", (note_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="note not found")
        conn.execute(
            "UPDATE inbox_notes SET content = ?, tags = ?, pinned = ? WHERE id = ?",
            (
                body.content if body.content is not None else row["content"],
                body.tags if body.tags is not None else row["tags"],
                int(row["pinned"] if body.pinned is None else body.pinned),
                note_id,
            ),
        )
        conn.commit()
        fresh = conn.execute("SELECT * FROM inbox_notes WHERE id = ?", (note_id,)).fetchone()
    finally:
        conn.close()
    return dict(fresh)


@router.delete("/inbox/{note_id}")
def delete_note(note_id: int) -> dict:
    conn = _conn()
    try:
        cur = conn.execute("DELETE FROM inbox_notes WHERE id = ?", (note_id,))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="note not found")
    finally:
        conn.close()
    return {"deleted": note_id}


@router.get("/settings")
def read_settings() -> dict:
    return get_settings()


@router.patch("/settings")
def patch_settings(body: SettingsIn) -> dict:
    try:
        return save_settings(body.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid settings") from exc


@router.post("/morning-brief/run")
def morning_brief(dry_run: bool = Query(default=False)) -> dict:
    return run_brief(dry_run=dry_run)
