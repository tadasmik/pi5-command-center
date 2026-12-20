import hashlib

from app.studio import docker_argv, project_dir


def test_path_traversal_does_not_create_outside_the_studio(client, data_dir):
    outside = data_dir / "escaped"
    response = client.post("/api/v1/studio/projects", json={"slug": "../escaped", "name": "x"})
    assert response.status_code == 400
    assert not outside.exists()
    encoded = client.get("/api/v1/studio/projects/..%2F..%2Fetc%2Fpasswd")
    assert encoded.status_code == 400


def test_project_spec_files_and_static_qa_does_not_execute(client, monkeypatch):
    calls: list[list[str]] = []
    monkeypatch.setattr("app.studio.docker_available", lambda: False)

    def refuse(argv: list[str], timeout: int = 15) -> tuple[int, str]:
        del timeout
        calls.append(argv)
        raise AssertionError("project code or docker was executed")

    monkeypatch.setattr("app.studio.run_command", refuse)
    created = client.post("/api/v1/studio/projects", json={"slug": "sensor-lab", "name": "Sensor Lab"})
    assert created.status_code == 201
    saved = client.put(
        "/api/v1/studio/projects/sensor-lab/spec",
        json={"content": "# Sensor Lab\n\nStatic spec only.\n"},
    )
    assert saved.status_code == 200
    assert "Static spec only" in saved.json()["spec"]
    project = project_dir("sensor-lab")
    script = project / "unsafe.py"
    script.write_text("raise SystemExit('executed')\n", encoding="utf-8")
    files = client.get("/api/v1/studio/projects/sensor-lab/files")
    assert files.status_code == 200
    assert {item["path"] for item in files.json()["files"]} >= {"spec.md", "unsafe.py"}
    qa = client.post("/api/v1/studio/projects/sensor-lab/run-qa")
    assert qa.status_code == 200
    body = qa.json()
    assert body["sandbox"] == "static"
    assert body["docker_available"] is False
    assert body["exit_code"] == 0
    assert "was not executed" in body["output"]
    assert calls == []
    assert any("usermod -aG docker" in line for line in body["setup"])


def test_docker_argv_is_hardened_when_the_socket_works(client, monkeypatch):
    seen: list[list[str]] = []
    monkeypatch.setattr("app.studio.docker_available", lambda: True)
    monkeypatch.setattr("app.studio.docker_image_present", lambda image="python:3.12-alpine": True)

    def capture(argv: list[str], timeout: int = 15) -> tuple[int, str]:
        del timeout
        seen.append(argv)
        return 0, "OK spec.md present\n"

    monkeypatch.setattr("app.studio.run_command", capture)
    assert client.post("/api/v1/studio/projects", json={"slug": "box-test", "name": "Box"}).status_code == 201
    response = client.post("/api/v1/studio/projects/box-test/run-qa")
    assert response.status_code == 200
    assert response.json()["sandbox"] == "docker"
    argv = seen[0]
    assert argv[0] == "docker"
    assert "--network" in argv and argv[argv.index("--network") + 1] == "none"
    assert "--read-only" in argv
    assert "--cap-drop" in argv
    assert "65534:65534" in argv
    assert all(";" not in part and "&&" not in part for part in argv[:-1])
    built = docker_argv(project_dir("box-test"))
    assert built[0] == "docker"
    assert "--network" in built


def test_oversized_upload_is_413(client):
    blob = b"x" * ((5 * 1024 * 1024) + 1)
    response = client.post(
        "/api/v1/studio/dropzone/parse",
        files={"file": ("big.xml", blob, "application/xml")},
    )
    assert response.status_code == 413


def test_malformed_and_xxe_xml_are_rejected(client, tmp_path):
    canary = tmp_path / "secret.txt"
    canary.write_text("CANARY-SECRET-VALUE", encoding="utf-8")
    malformed = client.post(
        "/api/v1/studio/dropzone/parse",
        files={"file": ("bad.xml", b"<nmaprun>", "application/xml")},
    )
    assert malformed.status_code == 400
    xxe = f"""<?xml version="1.0"?>
<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file://{canary}">]>
<nmaprun><host>&xxe;</host></nmaprun>
""".encode("utf-8")
    rejected = client.post(
        "/api/v1/studio/dropzone/parse",
        files={"file": ("xxe.xml", xxe, "application/xml")},
    )
    assert rejected.status_code == 400
    assert "CANARY-SECRET-VALUE" not in rejected.text
    assert canary.read_text(encoding="utf-8") == "CANARY-SECRET-VALUE"


def test_nmap_summary_markdown(client):
    xml = b"""<?xml version="1.0"?>
<nmaprun>
  <host>
    <status state="up"/>
    <address addr="198.51.100.20" addrtype="ipv4"/>
    <ports>
      <port protocol="tcp" portid="22"><state state="open"/><service name="ssh"/></port>
    </ports>
  </host>
</nmaprun>
"""
    response = client.post(
        "/api/v1/studio/dropzone/parse",
        files={"file": ("scan.xml", xml, "application/xml")},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["kind"] == "nmap"
    assert body["stats"]["hosts"] == 1
    assert body["stats"]["open_ports"] == 1
    assert "198.51.100.20" in body["markdown"]
    hidden = client.post(
        "/api/v1/studio/dropzone/parse?redact=true",
        files={"file": ("scan.xml", xml, "application/xml")},
    )
    assert "198.51.100.20" not in hidden.json()["markdown"]


def test_demo_mode_is_isolated_from_live_studio_and_database(client, data_dir):
    live = data_dir / "command_center.db"
    from app.db import connect, secure_sqlite

    conn = connect(live)
    conn.execute(
        """
        INSERT INTO dev_projects (slug, name, repo_path, status, preview_port, updated_at)
        VALUES ('marker', 'marker', '/tmp/marker', 'live', NULL, '2020-01-01T00:00:00Z')
        """
    )
    conn.commit()
    conn.execute("PRAGMA wal_checkpoint(FULL)")
    conn.close()
    secure_sqlite(live)
    before = hashlib.sha256(live.read_bytes()).hexdigest()
    sentinel = data_dir / "dev-studio"
    sentinel.mkdir()
    assert client.post("/api/v1/demo-mode", json={"enabled": True}).status_code == 200
    listed = client.get("/api/v1/studio/projects")
    assert listed.status_code == 200
    assert any(item["slug"] == "demo-sensor" for item in listed.json()["projects"])
    assert listed.json()["location"] == "demo-studio"
    created = client.post("/api/v1/studio/projects", json={"slug": "demo-extra", "name": "Extra"})
    assert created.status_code == 201
    assert not (sentinel / "demo-sensor").exists()
    assert not (sentinel / "demo-extra").exists()
    sample = client.post("/api/v1/studio/dropzone/sample", json={"sample": "nmap"})
    assert sample.status_code == 200
    assert sample.json()["kind"] == "nmap"
    assert "192.0.2.10" in sample.json()["markdown"]
    wazuh = client.post("/api/v1/studio/dropzone/sample", json={"sample": "wazuh"})
    assert wazuh.status_code == 200
    assert wazuh.json()["stats"]["alerts"] == 1
    assert hashlib.sha256(live.read_bytes()).hexdigest() == before
    conn = connect(live)
    marker = conn.execute("SELECT slug FROM dev_projects").fetchone()
    conn.close()
    assert marker["slug"] == "marker"


def test_samples_are_not_served_outside_demo(client):
    response = client.post("/api/v1/studio/dropzone/sample", json={"sample": "nmap"})
    assert response.status_code == 404
