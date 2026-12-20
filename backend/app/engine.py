"""Script-first watcher engine. Routine polling never calls an LLM."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx

from app.ats import DEFAULT_BOARDS, board_url, evaluate_job, parse_jobs
from app.config import demo_mode_enabled, setting
from app.db import active_db_path, connect, secure_sqlite, utc_now_iso
from app.probes import normalize_tailscale, run
from app.ssrf import SSRFError, assert_public_http_url
from defusedxml import ElementTree

CHICAGO = ZoneInfo("America/Chicago")
ALLOWED_TYPES = {"ats", "cisa_kev", "custom_url", "uptime"}
CISA_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
KEV_KEYWORDS = ("linux", "python", "docker", "pfsense", "proxmox", "windows")
UPTIME_UNITS = (
    ("openclaw-gateway", ["systemctl", "--user", "is-active", "openclaw-gateway"]),
    ("pi5-command-center", ["systemctl", "--user", "is-active", "pi5-command-center"]),
    ("tailscaled", ["systemctl", "is-active", "tailscaled"]),
    ("ssh", ["systemctl", "is-active", "ssh"]),
    ("docker", ["systemctl", "is-active", "docker"]),
)


def default_settings() -> dict:
    return {"immediate_threshold": 85, "quiet_start": "23:30", "quiet_end": "07:30"}


def _minutes(value: str) -> int:
    hour, minute = value.split(":")
    return int(hour) * 60 + int(minute)


def is_quiet(now: datetime | None = None, settings: dict | None = None) -> bool:
    config = settings or get_settings()
    current = (now or datetime.now(timezone.utc)).astimezone(CHICAGO)
    minute = current.hour * 60 + current.minute
    start = _minutes(str(config.get("quiet_start") or "23:30"))
    end = _minutes(str(config.get("quiet_end") or "07:30"))
    if start <= end:
        return start <= minute < end
    return minute >= start or minute < end


def get_settings() -> dict:
    conn = connect(active_db_path())
    try:
        row = conn.execute("SELECT value FROM app_settings WHERE key = 'notify'").fetchone()
    finally:
        conn.close()
    merged = default_settings()
    if row and row["value"]:
        try:
            stored = json.loads(row["value"])
        except json.JSONDecodeError:
            stored = {}
        if isinstance(stored, dict):
            merged.update(stored)
    return merged


def save_settings(updates: dict) -> dict:
    current = get_settings()
    for key in ("immediate_threshold", "quiet_start", "quiet_end"):
        if key in updates:
            current[key] = updates[key]
    if not isinstance(current["immediate_threshold"], int) or not 0 <= current["immediate_threshold"] <= 100:
        raise ValueError("invalid threshold")
    _minutes(str(current["quiet_start"]))
    _minutes(str(current["quiet_end"]))
    path = active_db_path()
    conn = connect(path)
    try:
        conn.execute(
            "INSERT INTO app_settings (key, value) VALUES ('notify', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (json.dumps(current),),
        )
        conn.commit()
    finally:
        conn.close()
        secure_sqlite(path)
    return current


def fetch_text(url: str) -> str:
    if demo_mode_enabled():
        raise RuntimeError("demo mode blocks outbound fetch")
    assert_public_http_url(url)
    current = url
    with httpx.Client(timeout=15.0, follow_redirects=False) as client:
        for _ in range(3):
            assert_public_http_url(current)
            response = client.get(current)
            if response.status_code in {301, 302, 303, 307, 308}:
                location = response.headers.get("location")
                if not location:
                    raise SSRFError("redirect missing location")
                current = str(httpx.URL(current).join(location))
                continue
            response.raise_for_status()
            return response.text
    raise SSRFError("too many redirects")


def default_ats_config() -> dict:
    return {
        "boards": DEFAULT_BOARDS,
        "extra_block_keywords": [],
        "immediate_threshold": 85,
    }


def ensure_default_watchers() -> None:
    path = active_db_path()
    conn = connect(path)
    try:
        existing = {row["watcher_type"] for row in conn.execute("SELECT watcher_type FROM watchers")}
        now = utc_now_iso()
        specs = []
        if "ats" not in existing:
            specs.append(("ATS Job Radar", "ats", default_ats_config(), 30, "digest"))
        if "cisa_kev" not in existing:
            specs.append(("CISA KEV", "cisa_kev", {"keywords": list(KEV_KEYWORDS)}, 360, "digest"))
        if "uptime" not in existing:
            specs.append(("Tailscale & services", "uptime", {"peers": [], "services": [name for name, _cmd in UPTIME_UNITS]}, 30, "immediate"))
        for name, watcher_type, config, interval, delivery in specs:
            conn.execute(
                """
                INSERT INTO watchers (name, watcher_type, config_json, interval_minutes, enabled, last_run_utc, last_status, delivery_mode)
                VALUES (?, ?, ?, ?, 1, NULL, 'new', ?)
                """,
                (name, watcher_type, json.dumps(config), interval, delivery),
            )
        if specs:
            conn.commit()
    finally:
        conn.close()
        secure_sqlite(path)


def _load_config(raw: str | None) -> dict:
    try:
        parsed = json.loads(raw or "{}")
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _insert_item(conn, watcher_id: int, item: dict) -> bool:
    cur = conn.execute(
        """
        INSERT OR IGNORE INTO watcher_items (
            watcher_id, item_key, title, summary, url, category, status, created_at,
            track, lane, score, filter_reason, briefed_at, posted_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)
        """,
        (
            watcher_id,
            item["item_key"],
            item.get("title"),
            item.get("summary"),
            item.get("url"),
            item.get("category"),
            item.get("status") or "new",
            utc_now_iso(),
            item.get("track"),
            item.get("lane"),
            item.get("score"),
            item.get("filter_reason"),
            item.get("posted_at"),
        ),
    )
    return cur.rowcount > 0


def _demo_jobs() -> list[dict[str, str]]:
    posted = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return [
        {
            "id": "demo-soc",
            "title": "Junior SOC Analyst",
            "company": "demo-board",
            "location": "Chicago, IL",
            "url": "https://example.com/jobs/junior-soc",
            "description": "Linux Python SIEM. New grad May 2027. Full-time.",
            "posted_at": posted,
        },
        {
            "id": "demo-return",
            "title": "Security Intern",
            "company": "demo-board",
            "location": "Chicago, IL",
            "url": "https://example.com/jobs/security-intern",
            "description": "Students returning to school in Fall 2027.",
            "posted_at": posted,
        },
    ]


def collect_jobs(config: dict, fetcher) -> list[dict]:
    if demo_mode_enabled():
        jobs = []
        for job in _demo_jobs():
            jobs.append(evaluate_job(job, config.get("extra_block_keywords") or []))
        return jobs
    collected = []
    for board in config.get("boards") or []:
        if not isinstance(board, dict) or not board.get("enabled", True):
            continue
        provider = str(board.get("provider") or "")
        slug = str(board.get("slug") or "")
        try:
            url = board_url(provider, slug)
            payload = json.loads(fetcher(url))
        except (ValueError, httpx.HTTPError, json.JSONDecodeError, SSRFError):
            continue
        for job in parse_jobs(provider, slug, payload):
            job["provider"] = provider
            collected.append(evaluate_job(job, config.get("extra_block_keywords") or []))
    return collected


def collect_kev(config: dict, fetcher) -> list[dict]:
    if demo_mode_enabled():
        return [
            {
                "item_key": "kev:DEMO-KEV-001",
                "title": "DEMO-KEV-001 synthetic Linux Docker notice",
                "summary": "Synthetic KEV hit for DEMO MODE. Not a live advisory.",
                "url": "https://www.cisa.gov/known-exploited-vulnerabilities-catalog",
                "category": "kev",
                "status": "new",
                "track": None,
                "lane": None,
                "score": None,
                "filter_reason": None,
                "posted_at": utc_now_iso(),
            }
        ]
    payload = json.loads(fetcher(CISA_URL))
    keywords = [str(item).lower() for item in (config.get("keywords") or KEV_KEYWORDS)]
    vulns = payload.get("vulnerabilities") if isinstance(payload, dict) else []
    items = []
    for vuln in vulns if isinstance(vulns, list) else []:
        if not isinstance(vuln, dict):
            continue
        blob = " ".join(
            str(vuln.get(key) or "")
            for key in ("vulnerabilityName", "shortDescription", "vendorProject", "product", "cveID")
        ).lower()
        if keywords and not any(keyword in blob for keyword in keywords):
            continue
        cve = str(vuln.get("cveID") or vuln.get("vulnerabilityName") or "")
        if not cve:
            continue
        items.append(
            {
                "item_key": f"kev:{cve}",
                "title": f"{cve} {vuln.get('vulnerabilityName') or ''}".strip(),
                "summary": str(vuln.get("shortDescription") or "")[:500],
                "url": "https://www.cisa.gov/known-exploited-vulnerabilities-catalog",
                "category": "kev",
                "status": "new",
                "posted_at": str(vuln.get("dateAdded") or ""),
            }
        )
    return items


def collect_custom(config: dict, fetcher) -> list[dict]:
    url = str(config.get("url") or "")
    if demo_mode_enabled():
        return [
            {
                "item_key": "custom:demo-feed",
                "title": "Demo venue listing",
                "summary": "Synthetic custom feed item.",
                "url": "https://example.com/events/demo",
                "category": "custom",
                "status": "new",
            }
        ]
    assert_public_http_url(url)
    body = fetcher(url)
    stripped = body.lstrip()
    items = []
    if stripped.startswith("<"):
        root = ElementTree.fromstring(stripped)
        for node in root.findall(".//item"):
            title = (node.findtext("title") or "untitled").strip()
            link = (node.findtext("link") or url).strip()
            guid = (node.findtext("guid") or link or title).strip()
            items.append(
                {
                    "item_key": f"rss:{guid}"[:300],
                    "title": title[:240],
                    "summary": (node.findtext("description") or "")[:500],
                    "url": link,
                    "category": "custom",
                    "status": "new",
                }
            )
        return items
    payload = json.loads(body)
    rows = payload if isinstance(payload, list) else payload.get("items", []) if isinstance(payload, dict) else []
    for row in rows:
        if not isinstance(row, dict):
            continue
        key = str(row.get("id") or row.get("url") or row.get("title") or "")
        if not key:
            continue
        items.append(
            {
                "item_key": f"url:{key}"[:300],
                "title": str(row.get("title") or key)[:240],
                "summary": str(row.get("summary") or "")[:500],
                "url": str(row.get("url") or url),
                "category": "custom",
                "status": "new",
            }
        )
    return items


def _service_states() -> list[tuple[str, str]]:
    states = []
    for name, cmd in UPTIME_UNITS:
        _code, out, _err = run(cmd)
        states.append((f"service:{name}", "up" if out.strip() == "active" else "down"))
    return states


def _peer_states() -> list[tuple[str, str]]:
    if demo_mode_enabled():
        return [("peer:demo-laptop", "up"), ("peer:demo-phone", "down")]
    code, out, _err = run(["tailscale", "status", "--json"])
    if code != 0 or not out.strip():
        return [("peer:tailscale", "down")]
    try:
        payload = json.loads(out)
    except json.JSONDecodeError:
        return [("peer:tailscale", "down")]
    normalized = normalize_tailscale(payload)
    states = []
    for peer in normalized.get("peers") or []:
        host = str(peer.get("host_name") or "peer")
        states.append((f"peer:{host}", "up" if peer.get("online") else "down"))
    return states


def detect_transitions(conn, observed: list[tuple[str, str]]) -> list[dict]:
    items = []
    for key, state in observed:
        previous = conn.execute("SELECT state FROM uptime_states WHERE state_key = ?", (key,)).fetchone()
        changed = previous is not None and previous["state"] != state
        conn.execute(
            "INSERT INTO uptime_states (state_key, state, updated_at) VALUES (?, ?, ?) ON CONFLICT(state_key) DO UPDATE SET state = excluded.state, updated_at = excluded.updated_at",
            (key, state, utc_now_iso()),
        )
        if previous is None or not changed:
            continue
        items.append(
            {
                "item_key": f"uptime:{key}:{utc_now_iso()}",
                "title": f"{key} {previous['state']} -> {state}",
                "summary": "state change",
                "url": "",
                "category": "uptime",
                "status": "new",
                "state_change": True,
            }
        )
    return items


def collect_uptime(conn) -> list[dict]:
    if demo_mode_enabled():
        observed = [
            ("service:openclaw-gateway", "up"),
            ("service:pi5-command-center", "up"),
            ("service:tailscaled", "up"),
            ("service:ssh", "up"),
            ("service:docker", "down"),
            ("peer:demo-laptop", "up"),
            ("peer:demo-phone", "down"),
        ]
    else:
        observed = _service_states() + _peer_states()
    return detect_transitions(conn, observed)


def send_telegram(text: str) -> dict:
    if demo_mode_enabled():
        return {"sent": False, "reason": "demo"}
    token = setting("TELEGRAM_BOT_TOKEN", "").strip()
    chat = setting("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat:
        return {"sent": False, "reason": "unset"}
    if not chat.lstrip("-").isdigit():
        return {"sent": False, "reason": "invalid chat"}
    try:
        response = httpx.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat, "text": text[:3500]},
            timeout=15.0,
        )
        response.raise_for_status()
    except httpx.HTTPError:
        return {"sent": False, "reason": "failed"}
    return {"sent": True, "reason": "sent"}


def _should_ping(item: dict, delivery_mode: str, settings: dict) -> bool:
    if item.get("status") == "filtered":
        return False
    if item.get("state_change"):
        return True
    score = item.get("score") or 0
    high = item.get("category") == "job" and score >= int(settings.get("immediate_threshold") or 85)
    if delivery_mode == "immediate" or high:
        return not is_quiet(settings=settings)
    return False


def run_watcher(watcher_id: int, fetcher=None) -> dict:
    getter = fetch_text if fetcher is None else fetcher
    path = active_db_path()
    conn = connect(path)
    try:
        watcher = conn.execute("SELECT * FROM watchers WHERE id = ?", (watcher_id,)).fetchone()
        if watcher is None:
            return {"ok": False, "error": "not found"}
        config = _load_config(watcher["config_json"])
        kind = watcher["watcher_type"]
        if kind == "ats":
            raw_items = []
            for job in collect_jobs(config, getter):
                raw_items.append(
                    {
                        "item_key": f"job:{job.get('provider', 'board')}:{job['company']}:{job['id']}",
                        "title": job["title"],
                        "summary": f"{job['company']} · {job['location']} · {job['track']}/{job['lane']}",
                        "url": job["url"],
                        "category": "job",
                        "status": job["status"],
                        "track": job["track"],
                        "lane": job["lane"],
                        "score": job["score"],
                        "filter_reason": job["filter_reason"],
                        "posted_at": job.get("posted_at"),
                    }
                )
        elif kind == "cisa_kev":
            raw_items = collect_kev(config, getter)
        elif kind == "custom_url":
            raw_items = collect_custom(config, getter)
        elif kind == "uptime":
            raw_items = collect_uptime(conn)
        else:
            raw_items = []
        inserted = 0
        settings = get_settings()
        if config.get("immediate_threshold") is not None:
            settings["immediate_threshold"] = int(config["immediate_threshold"])
        for item in raw_items:
            if not _insert_item(conn, watcher_id, item):
                continue
            inserted += 1
            if _should_ping(item, watcher["delivery_mode"] or "digest", settings):
                send_telegram(f"{watcher['name']}: {item.get('title')}")
        conn.execute(
            "UPDATE watchers SET last_run_utc = ?, last_status = ? WHERE id = ?",
            (utc_now_iso(), "ok", watcher_id),
        )
        conn.commit()
        return {"ok": True, "inserted": inserted, "seen": len(raw_items)}
    except (SSRFError, httpx.HTTPError, json.JSONDecodeError, ValueError) as exc:
        conn.execute(
            "UPDATE watchers SET last_run_utc = ?, last_status = ? WHERE id = ?",
            (utc_now_iso(), "error", watcher_id),
        )
        conn.commit()
        return {"ok": False, "error": exc.__class__.__name__}
    finally:
        conn.close()
        secure_sqlite(path)


def run_due_watchers(fetcher=None) -> dict:
    getter = fetch_text if fetcher is None else fetcher
    ensure_default_watchers()
    conn = connect(active_db_path())
    try:
        rows = conn.execute("SELECT id, interval_minutes, last_run_utc, enabled FROM watchers").fetchall()
    finally:
        conn.close()
    ran = 0
    now = datetime.now(timezone.utc)
    for row in rows:
        if not row["enabled"]:
            continue
        interval = int(row["interval_minutes"] or 30)
        if row["last_run_utc"]:
            try:
                last = datetime.fromisoformat(row["last_run_utc"].replace("Z", "+00:00"))
            except ValueError:
                last = now - timedelta(days=1)
            if now - last < timedelta(minutes=interval):
                continue
        run_watcher(int(row["id"]), getter)
        ran += 1
    return {"ran": ran}
