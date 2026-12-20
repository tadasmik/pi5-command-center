import hashlib
import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.ats import DEFAULT_BOARDS, evaluate_job, parse_jobs
from app.db import connect, secure_sqlite
from app.engine import detect_transitions, is_quiet
from app.ssrf import SSRFError, assert_public_http_url


def _resolver(host, _port):
    addresses = {
        "ok.example": "93.184.216.34",
        "lan.example": "192.168.1.20",
        "loop.example": "127.0.0.1",
        "meta.example": "169.254.169.254",
        "cgnat.example": ".".join(["100", "64", "8", "8"]),
    }
    if host not in addresses:
        raise OSError(host)
    return [(None, None, None, None, (addresses[host], 0))]


def test_systemd_timers_match_the_schedule():
    from app.config import PROJECT_ROOT

    watchers = (PROJECT_ROOT / "systemd" / "pi5-watchers.timer").read_text(encoding="utf-8")
    brief = (PROJECT_ROOT / "systemd" / "pi5-morning-brief.timer").read_text(encoding="utf-8")
    assert "OnUnitActiveSec=30min" in watchers
    assert "OnCalendar=*-*-* 08:00:00" in brief
    assert "America/Chicago" in brief


def test_default_board_list_has_the_verified_28():
    assert len(DEFAULT_BOARDS) == 28
    slugs = {(board["provider"], board["slug"]) for board in DEFAULT_BOARDS}
    assert ("greenhouse", "optiver") in slugs
    assert ("greenhouse", "hopscotchprimarycare") in slugs
    assert ("smartrecruiters", "Wabtec") in slugs
    assert ("ashby", "ScribdInc") in slugs
    assert ("lever", "anything") not in slugs


def test_ssrf_blocks_local_private_metadata_and_cgnat():
    assert_public_http_url("https://ok.example/jobs", resolver=_resolver)
    blocked = [
        "http://127.0.0.1/latest",
        "http://10.1.1.1/",
        "http://192.168.0.8/",
        "http://169.254.169.254/latest",
        "http://localhost/admin",
        "http://lan.example/a",
        "http://loop.example/a",
        "http://meta.example/a",
        "http://cgnat.example/a",
        "file:///etc/passwd",
        "http://" + ".".join(["100", "64", "0", "2"]) + "/x",
    ]
    for url in blocked:
        try:
            assert_public_http_url(url, resolver=_resolver)
        except SSRFError:
            continue
        raise AssertionError(url)


def test_parsers_for_each_provider():
    greenhouse = parse_jobs(
        "greenhouse",
        "optiver",
        {"jobs": [{"id": 7, "title": "Junior SOC Analyst", "absolute_url": "https://example.com/g", "location": {"name": "Chicago"}, "content": "Linux"}]},
    )
    lever = parse_jobs(
        "lever",
        "example",
        [{"id": "l1", "text": "IT Intern", "hostedUrl": "https://example.com/l", "categories": {"location": "Remote, United States"}, "descriptionPlain": "DNS", "createdAt": 1790000000000}],
    )
    ashby = parse_jobs(
        "ashby",
        "clickup",
        {"jobs": [{"id": "a1", "title": "Help Desk", "jobUrl": "https://example.com/a", "location": "Chicago, IL", "descriptionPlain": "Python"}]},
    )
    smart = parse_jobs(
        "smartrecruiters",
        "Wabtec",
        {"content": [{"id": "s1", "name": "NOC Analyst", "location": {"city": "Chicago", "region": "IL"}, "description": "DHCP"}]},
    )
    assert greenhouse[0]["url"] == "https://example.com/g"
    assert lever[0]["title"] == "IT Intern"
    assert ashby[0]["company"] == "clickup"
    assert smart[0]["url"] == "https://jobs.smartrecruiters.com/Wabtec/s1"


def test_filters_and_deterministic_score():
    now = datetime(2026, 12, 19, 18, 0, tzinfo=timezone.utc)
    posted = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    good = evaluate_job(
        {
            "id": "1",
            "title": "Junior SOC Analyst",
            "company": "optiver",
            "location": "Chicago, IL",
            "url": "https://example.com/jobs/1",
            "description": "Linux Python SIEM. New grad May 2027.",
            "posted_at": posted,
        },
        now=now,
    )
    assert good["track"] == "cyber"
    assert good["lane"] == "entry"
    assert good["status"] == "new"
    assert good["score"] == 81
    assert good["fresh"] is True
    returning = evaluate_job(
        {
            "id": "2",
            "title": "Security Intern",
            "company": "demo",
            "location": "Chicago, IL",
            "url": "https://example.com/2",
            "description": "Applicants must be returning to school after the term.",
            "posted_at": posted,
        },
        now=now,
    )
    assert returning["status"] == "filtered"
    assert "returning to school" in returning["filter_reason"]
    years = evaluate_job(
        {
            "id": "3",
            "title": "Help Desk Technician",
            "company": "demo",
            "location": "Chicago",
            "url": "https://example.com/3",
            "description": "3+ years of support required.",
            "posted_at": posted,
        },
        now=now,
    )
    assert years["filter_reason"] == "experience blocker"
    cert = evaluate_job(
        {
            "id": "4",
            "title": "Security Analyst",
            "company": "demo",
            "location": "Remote, United States",
            "url": "https://example.com/4",
            "description": "CISSP required.",
            "posted_at": posted,
        },
        now=now,
    )
    assert cert["filter_reason"] == "certification blocker"
    senior = evaluate_job(
        {
            "id": "5",
            "title": "Senior SOC Analyst",
            "company": "demo",
            "location": "Chicago",
            "url": "https://example.com/5",
            "description": "Linux",
            "posted_at": posted,
        },
        now=now,
    )
    assert senior["filter_reason"].startswith("title blocked")


def test_quiet_hours_window():
    chicago = ZoneInfo("America/Chicago")
    settings = {"quiet_start": "23:30", "quiet_end": "07:30"}
    assert is_quiet(datetime(2026, 12, 19, 23, 45, tzinfo=chicago), settings) is True
    assert is_quiet(datetime(2026, 12, 19, 7, 15, tzinfo=chicago), settings) is True
    assert is_quiet(datetime(2026, 12, 19, 8, 0, tzinfo=chicago), settings) is False
    assert is_quiet(datetime(2026, 12, 19, 12, 0, tzinfo=chicago), settings) is False


def test_watcher_crud_dedup_and_filtered_log(client, monkeypatch):
    listed = client.get("/api/v1/automations/watchers")
    assert listed.status_code == 200
    ats = next(row for row in listed.json()["watchers"] if row["watcher_type"] == "ats")
    disabled = client.patch(
        f"/api/v1/automations/watchers/{ats['id']}",
        json={"enabled": False, "delivery_mode": "immediate"},
    )
    assert disabled.status_code == 200
    assert disabled.json()["enabled"] is False
    patched = client.patch(
        f"/api/v1/automations/watchers/{ats['id']}",
        json={
            "enabled": True,
            "delivery_mode": "digest",
            "config": {
                "boards": [{"provider": "greenhouse", "slug": "optiver", "enabled": True}],
                "extra_block_keywords": [],
            },
        },
    )
    assert patched.status_code == 200
    created = client.post(
        "/api/v1/automations/watchers",
        json={"name": "Venue feed", "watcher_type": "custom_url", "config": {"url": "http://127.0.0.1/secret"}, "delivery_mode": "digest"},
    )
    assert created.status_code == 400
    payload = {
        "jobs": [
            {
                "id": 10,
                "title": "Junior SOC Analyst",
                "absolute_url": "https://example.com/jobs/10",
                "location": {"name": "Chicago, IL"},
                "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "content": "Linux Python SIEM. New grad May 2027.",
            },
            {
                "id": 11,
                "title": "Help Desk Technician",
                "absolute_url": "https://example.com/jobs/11",
                "location": {"name": "Chicago"},
                "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "content": "3+ years required.",
            },
        ]
    }

    def fetcher(url: str) -> str:
        assert url.startswith("https://boards-api.greenhouse.io/")
        return json.dumps(payload)

    monkeypatch.setattr("app.engine.fetch_text", fetcher)
    first = client.post(f"/api/v1/automations/watchers/{ats['id']}/run")
    second = client.post(f"/api/v1/automations/watchers/{ats['id']}/run")
    assert first.status_code == 200
    assert first.json()["inserted"] == 2
    assert second.json()["inserted"] == 0
    filtered = client.get("/api/v1/automations/items?status=filtered")
    assert any("experience blocker" in (item["filter_reason"] or "") for item in filtered.json()["items"])
    fresh = client.get("/api/v1/automations/items?track=cyber&min_score=80")
    assert fresh.json()["items"][0]["score"] == 81


def test_uptime_transition_detection(data_dir):
    del data_dir
    from app.config import command_center_db

    conn = connect(command_center_db())
    assert detect_transitions(conn, [("service:ssh", "up")]) == []
    conn.commit()
    changes = detect_transitions(conn, [("service:ssh", "down")])
    conn.commit()
    conn.close()
    assert changes[0]["title"] == "service:ssh up -> down"
    assert changes[0]["state_change"] is True


def test_morning_brief_is_idempotent(client, monkeypatch):
    monkeypatch.setattr("app.ssrf.resolve_ips", lambda host, resolver=None: ["93.184.216.34"])
    monkeypatch.setattr("app.briefing.send_telegram", lambda text: {"sent": False, "reason": "test"})
    watcher = client.post(
        "/api/v1/automations/watchers",
        json={"name": "Notes", "watcher_type": "custom_url", "config": {"url": "https://ok.example/feed"}, "delivery_mode": "digest"},
    )
    assert watcher.status_code == 201
    from app.db import active_db_path

    conn = connect(active_db_path())
    conn.execute(
        """
        INSERT INTO watcher_items (watcher_id, item_key, title, summary, url, category, status, created_at, track, lane, score)
        VALUES (?, 'job:test', 'Junior SOC Analyst', 'optiver · Chicago', 'https://example.com/jobs/1', 'job', 'new', ?, 'cyber', 'entry', 81)
        """,
        (watcher.json()["id"], datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")),
    )
    conn.commit()
    conn.close()
    preview = client.post("/api/v1/automations/morning-brief/run?dry_run=true")
    assert preview.status_code == 200
    assert preview.json()["item_count"] == 1
    assert "Junior SOC Analyst" in preview.json()["markdown"]
    sent = client.post("/api/v1/automations/morning-brief/run?dry_run=false")
    assert sent.json()["item_count"] == 1
    again = client.post("/api/v1/automations/morning-brief/run?dry_run=false")
    assert again.json()["item_count"] == 0


def test_application_tracker_and_inbox(client):
    created = client.post(
        "/api/v1/automations/applications",
        json={"company": "Optiver", "role": "Junior SOC Analyst", "url": "https://example.com/jobs/1", "resume_track": "cyber"},
    )
    assert created.status_code == 201
    assert created.json()["status"] == "Applied"
    follow = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    from app.db import active_db_path

    conn = connect(active_db_path())
    conn.execute("UPDATE applications SET follow_up_at = ? WHERE id = ?", (follow, created.json()["id"]))
    conn.commit()
    conn.close()
    listed = client.get("/api/v1/automations/applications")
    assert listed.json()["applications"][0]["follow_up_due"] is True
    patched = client.patch(f"/api/v1/automations/applications/{created.json()['id']}", json={"status": "Interview"})
    assert patched.json()["status"] == "Interview"
    assert client.delete(f"/api/v1/automations/applications/{created.json()['id']}").status_code == 200
    note = client.post("/api/v1/automations/inbox", json={"content": "Call the recruiter", "tags": "jobs", "pinned": True})
    assert note.status_code == 201
    changed = client.patch(f"/api/v1/automations/inbox/{note.json()['id']}", json={"pinned": False})
    assert changed.json()["pinned"] == 0
    assert client.delete(f"/api/v1/automations/inbox/{note.json()['id']}").status_code == 200


def test_demo_mode_does_not_fetch_or_touch_live_db(client, data_dir, monkeypatch):
    live = data_dir / "command_center.db"
    conn = connect(live)
    conn.execute("INSERT INTO inbox_notes (source, tags, content, pinned, created_at) VALUES ('live', '', 'marker', 0, '2020-01-01T00:00:00Z')")
    conn.commit()
    conn.execute("PRAGMA wal_checkpoint(FULL)")
    conn.close()
    secure_sqlite(live)
    before = hashlib.sha256(live.read_bytes()).hexdigest()

    def explode(url: str) -> str:
        raise AssertionError(url)

    monkeypatch.setattr("app.engine.fetch_text", explode)
    monkeypatch.setattr("app.engine.httpx.post", explode)
    assert client.post("/api/v1/demo-mode", json={"enabled": True}).status_code == 200
    watchers = client.get("/api/v1/automations/watchers")
    ats = next(row for row in watchers.json()["watchers"] if row["watcher_type"] == "ats")
    ran = client.post(f"/api/v1/automations/watchers/{ats['id']}/run")
    assert ran.status_code == 200
    assert ran.json()["demo_mode"] is True
    assert ran.json()["inserted"] == 2
    validated = client.post("/api/v1/automations/boards/validate", json={"provider": "greenhouse", "slug": "optiver"})
    assert validated.json()["ok"] is True
    assert hashlib.sha256(live.read_bytes()).hexdigest() == before
