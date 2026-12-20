import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("PI5_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PI5_DEV_STUDIO", str(tmp_path / "dev-studio"))
    monkeypatch.setenv("DEMO_MODE", "false")
    monkeypatch.delenv("REDACT_IPS", raising=False)
    return tmp_path


@pytest.fixture()
def client(data_dir):
    from app.main import create_app

    return TestClient(create_app())
