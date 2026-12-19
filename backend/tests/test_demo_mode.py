import hashlib
import json

from app.config import command_center_db, demo_db
from app.db import connect, secure_sqlite
from app.redact import redact_text


INSERT = """
INSERT INTO telemetry_samples (
    ts_utc, cpu_temp_c, load_1m, load_5m, load_15m, ram_used_mb, ram_total_mb,
    disk_used_pct, disk_free_gb, failed_sys_units, failed_usr_units, gateway_active, anomaly_score
) VALUES (?, ?, 0.1, 0.1, 0.1, 100, 8000, ?, 20, ?, ?, ?, 0)
"""


def _insert(conn, ts, temp=40, disk=10, failed_sys=0, failed_usr=0, gateway=1):
    conn.execute(INSERT, (ts, temp, disk, failed_sys, failed_usr, gateway))
    conn.commit()


def test_summary_thresholds_round_trip(client):
    conn = connect(command_center_db())
    _insert(conn, "2026-12-19T12:00:00Z", temp=74.9, disk=79.9)
    conn.close()
    ok = client.get("/api/v1/infra/summary")
    assert ok.status_code == 200
    assert ok.json()["status"] == "OK"

    conn = connect(command_center_db())
    _insert(conn, "2026-12-19T13:00:00Z", temp=75, disk=80, failed_sys=1, gateway=0)
    conn.close()
    alert = client.get("/api/v1/infra/summary").json()
    assert alert["status"] == "ALERT"
    assert set(alert["reasons"]) == {"temp", "disk", "failed_units", "gateway"}


def test_demo_mode_uses_demo_db_and_leaves_live_db_bytes_unchanged(client):
    live = command_center_db()
    conn = connect(live)
    _insert(conn, "2020-01-01T00:00:00Z", temp=1.25, disk=3)
    conn.execute("PRAGMA wal_checkpoint(FULL)")
    conn.close()
    secure_sqlite(live)
    before = hashlib.sha256(live.read_bytes()).hexdigest()

    toggled = client.post("/api/v1/demo-mode", json={"enabled": True})
    assert toggled.status_code == 200
    assert toggled.json()["enabled"] is True
    assert toggled.json()["database"] == "demo.db"

    summary = client.get("/api/v1/infra/summary")
    assert summary.status_code == 200
    body = summary.json()
    assert body["demo_mode"] is True
    assert body["database"] == "demo.db"
    assert body["kpis"]["cpu_temp_c"] != 1.25
    assert body["status"] == "OK"

    telemetry = client.get("/api/v1/infra/telemetry?range=24h")
    assert telemetry.status_code == 200
    temps = [point["cpu_temp_c"] for point in telemetry.json()["points"]]
    assert max(temps) >= 75

    ssh = client.get("/api/v1/infra/ssh-events?hours=168&type=invalid_user")
    assert ssh.status_code == 200
    events = ssh.json()["events"]
    assert len(events) >= 30
    assert all(event["source_ip"].startswith("198.51.100.") for event in events)

    peers = client.get("/api/v1/infra/tailscale")
    assert peers.status_code == 200
    peer_body = peers.json()
    assert peer_body["source"] == "demo"
    assert any(peer["host_name"] == "demo-laptop" for peer in peer_body["peers"])

    services = client.get("/api/v1/infra/services")
    assert services.json()["source"] == "demo"

    after = hashlib.sha256(live.read_bytes()).hexdigest()
    assert after == before
    assert demo_db().exists()
    assert demo_db().resolve() != live.resolve()

    conn = connect(live)
    marker = conn.execute("SELECT cpu_temp_c FROM telemetry_samples").fetchone()
    conn.close()
    assert marker["cpu_temp_c"] == 1.25


def test_privacy_mode_redacts_demo_ips(client):
    assert client.post("/api/v1/demo-mode", json={"enabled": True}).status_code == 200
    hidden = client.get("/api/v1/infra/tailscale?redact=true")
    ssh = client.get("/api/v1/infra/ssh-events?hours=168&redact=true")
    assert hidden.status_code == 200
    assert ssh.status_code == 200
    blob = json.dumps(hidden.json()) + json.dumps(ssh.json())
    assert "192.0.2." not in blob
    assert "198.51.100." not in blob
    assert "203.0.113." not in blob
    assert "[redacted]" in blob
    constructed = ".".join(["100", "64", "12", "9"])
    assert redact_text(f"peer {constructed} ok") == "peer [redacted] ok"


def test_bad_range_and_ssh_type(client):
    assert client.get("/api/v1/infra/telemetry?range=1y").status_code == 400
    assert client.get("/api/v1/infra/ssh-events?type=drop").status_code == 400


def test_seed_refuses_live_database(data_dir):
    del data_dir
    import pytest

    from seed_demo import seed_database

    with pytest.raises(RuntimeError):
        seed_database(command_center_db(), reset=True)


def test_unit_files_do_not_reference_live_demo_mixup():
    from pathlib import Path

    from app.config import PROJECT_ROOT

    collector = Path(PROJECT_ROOT / "backend" / "collector.py").read_text(encoding="utf-8")
    seeder = Path(PROJECT_ROOT / "backend" / "seed_demo.py").read_text(encoding="utf-8")
    assert "command_center.db" in collector
    assert "refusing to seed the live command_center database" in seeder
