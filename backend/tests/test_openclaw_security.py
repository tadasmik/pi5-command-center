import hashlib
from urllib.parse import quote

from app.actions import COMMANDS
from app.fim import check_fim, sha256_file
from app.validate import ALLOWLISTED_ACTIONS

INJECTIONS = [
    "not-a-real-action",
    "health-check;id",
    "health-check&&id",
    "$(id)",
    "`id`",
    "health-check|id",
    "perm-audit;rm",
    "ssh-triage;cat",
    "../bin/sh",
    "health-check --extra",
    "health-check\nid",
]


def test_command_injection_is_rejected_and_does_not_execute(client, monkeypatch):
    calls: list[tuple[str, ...]] = []

    def fake(argv: tuple[str, ...]) -> tuple[int, str, int]:
        calls.append(argv)
        return 0, "should-not-run", 1

    monkeypatch.setattr("app.actions.execute_argv", fake)
    for payload in INJECTIONS:
        response = client.post("/api/v1/openclaw/run/" + quote(payload, safe=""))
        assert response.status_code in {403, 404}, payload
        if response.status_code == 403:
            assert response.json()["detail"] == "action_id is not allowlisted"
    assert calls == []


def test_allowlisted_runner_uses_exact_argv_and_logs_trigger(client, monkeypatch):
    calls: list[tuple[str, ...]] = []

    def fake(argv: tuple[str, ...]) -> tuple[int, str, int]:
        calls.append(tuple(argv))
        return 0, "ok\n", 15

    monkeypatch.setattr("app.actions.execute_argv", fake)
    response = client.post("/api/v1/openclaw/run/health-check?triggered_by=scheduler")
    assert response.status_code == 200
    body = response.json()
    assert body["exit_code"] == 0
    assert body["triggered_by"] == "scheduler"
    assert body["demo_mode"] is False
    assert calls == [COMMANDS["health-check"]]
    assert calls[0] == ("/home/openclaw-pi/bin/pi-health-check.sh",)
    runs = client.get("/api/v1/openclaw/runs").json()["runs"]
    assert runs[0]["action_id"] == "health-check"
    assert runs[0]["triggered_by"] == "scheduler"
    assert set(COMMANDS) == set(ALLOWLISTED_ACTIONS)


def test_argv_is_not_built_from_the_action_id():
    for action_id, argv in COMMANDS.items():
        assert action_id not in argv
        assert all(";" not in part and "|" not in part and "&" not in part for part in argv)
    source = (__import__("pathlib").Path(__file__).resolve().parents[1] / "app" / "actions.py").read_text(
        encoding="utf-8"
    )
    assert "shell=False" in source
    assert "shell=True" not in source


def test_fim_detects_content_and_mode_tamper(tmp_path):
    target = tmp_path / "watched.sh"
    target.write_text("echo ok\n", encoding="utf-8")
    target.chmod(0o700)
    digest = sha256_file(target)
    targets = [{"name": "watched.sh", "path": str(target), "sha256": digest, "mode": "700"}]
    assert check_fim(targets)[0]["status"] == "ok"
    target.write_text("echo tampered\n", encoding="utf-8")
    tampered = check_fim(targets)[0]
    assert tampered["status"] == "tampered"
    assert tampered["sha256"] != digest
    target.write_text("echo ok\n", encoding="utf-8")
    target.chmod(0o644)
    assert check_fim(targets)[0]["status"] == "tampered"
    missing = check_fim([{"name": "gone.sh", "path": str(tmp_path / "gone.sh"), "sha256": "abc", "mode": "700"}])
    assert missing[0]["status"] == "missing"


def test_live_fim_baseline_matches_current_scripts():
    statuses = {row["name"]: row["status"] for row in check_fim()}
    assert statuses == {"pi-health-check.sh": "ok", "ssh-log-triage.sh": "ok"}


def test_demo_mode_serves_mission_data_without_execution(client, monkeypatch):
    def boom(_argv: tuple[str, ...]) -> tuple[int, str, int]:
        raise AssertionError("host command executed during demo mode")

    monkeypatch.setattr("app.actions.execute_argv", boom)
    def refuse_live() -> dict:
        raise AssertionError("live status during demo")

    monkeypatch.setattr("app.routers.openclaw.live_status", refuse_live)
    assert client.post("/api/v1/demo-mode", json={"enabled": True}).status_code == 200
    status = client.get("/api/v1/openclaw/status")
    assert status.status_code == 200
    body = status.json()
    assert body["source"] == "demo"
    assert body["gateway"]["pid"] == 4242
    assert body["fim_ok"] is True
    crons = client.get("/api/v1/openclaw/crons").json()
    assert crons["demo_mode"] is True
    assert any(job["name"] == "Daily Pi health and SSH summary" for job in crons["jobs"])
    tokens = client.get("/api/v1/openclaw/tokens?days=7").json()
    assert tokens["demo_mode"] is True
    assert tokens["by_model"][0]["provider"] == "demo"
    run = client.post("/api/v1/openclaw/run/perm-audit")
    assert run.status_code == 200
    assert run.json()["demo_mode"] is True
    assert "DEMO" in run.json()["output_text"]


def test_redacted_run_history_hides_ips(client, monkeypatch):
    def fake(_argv: tuple[str, ...]) -> tuple[int, str, int]:
        return 0, "Accepted publickey for operator from 203.0.113.10 port 22\n", 4

    monkeypatch.setattr("app.actions.execute_argv", fake)
    assert client.post("/api/v1/openclaw/run/ssh-triage").status_code == 200
    hidden = client.get("/api/v1/openclaw/runs?redact=true").json()
    assert "203.0.113.10" not in str(hidden)
    assert "[redacted]" in str(hidden)


def test_fim_hash_helper_is_stable(tmp_path):
    target = tmp_path / "sample.txt"
    target.write_text("abc", encoding="utf-8")
    assert sha256_file(target) == hashlib.sha256(b"abc").hexdigest()
