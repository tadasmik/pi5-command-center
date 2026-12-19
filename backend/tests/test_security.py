from pathlib import Path

from app.config import PROJECT_ROOT


def test_unknown_action_is_forbidden_and_allowlisted_is_not(client):
    denied = client.post("/api/v1/openclaw/run/not-a-real-action")
    assert denied.status_code == 403
    injected = client.post("/api/v1/openclaw/run/health-check;id")
    assert injected.status_code == 403
    encoded = client.post("/api/v1/openclaw/run/%2e%2e")
    assert encoded.status_code in {403, 404}
    assert client.post("/api/v1/does-not-exist").status_code == 404
    allowed = client.post("/api/v1/openclaw/run/health-check")
    assert allowed.status_code == 501
    assert client.post("/api/v1/openclaw/run/ssh-triage").status_code == 501
    assert client.post("/api/v1/openclaw/run/perm-audit").status_code == 501


def test_path_traversal_slugs_are_400(client):
    bad = [
        "../etc/passwd",
        "..",
        "foo/bar",
        "Foo",
        "foo_bar",
        "foo bar",
        "",
        "ok/../../etc",
    ]
    for slug in bad:
        response = client.post("/api/v1/studio/projects", json={"slug": slug, "name": "x"})
        assert response.status_code == 400, slug
    encoded = client.get("/api/v1/studio/projects/..%2F..%2Fetc%2Fpasswd")
    assert encoded.status_code == 400
    assert client.get("/api/v1/studio/projects/Bad_Slug").status_code == 400
    missing = client.get("/api/v1/studio/projects/ok-slug")
    assert missing.status_code == 404
    deferred = client.post("/api/v1/studio/projects", json={"slug": "ok-slug", "name": "Ok"})
    assert deferred.status_code == 501


def test_units_bind_loopback_and_timer_is_five_minutes():
    service = (PROJECT_ROOT / "systemd" / "pi5-command-center.service").read_text(encoding="utf-8")
    timer = (PROJECT_ROOT / "systemd" / "pi5-collector.timer").read_text(encoding="utf-8")
    collector = (PROJECT_ROOT / "systemd" / "pi5-collector.service").read_text(encoding="utf-8")
    assert "--host 127.0.0.1" in service
    assert "--port 8080" in service
    assert "0.0.0.0" not in service
    assert "OnUnitActiveSec=5min" in timer
    assert "collector.py" in collector
    vite = (PROJECT_ROOT / "frontend" / "vite.config.ts").read_text(encoding="utf-8")
    assert 'host: "127.0.0.1"' in vite
    assert "0.0.0.0" not in vite
    assert Path(PROJECT_ROOT / "systemd" / "pi5-command-center.service").is_file()
