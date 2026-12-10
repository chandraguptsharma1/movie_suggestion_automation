from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.services.hf_sync_service import HFDatasetSyncService


def test_remote_auth_gate_protects_api_when_studio_key_set(monkeypatch):
    monkeypatch.setattr(settings, "studio_access_key", "secret-pass-123")
    monkeypatch.setattr(settings, "allowed_origins", ["https://studio.vercel.app"])
    client = TestClient(app)

    assert client.get("/api/health").status_code == 200
    assert client.get("/api/auth/status").json()["auth_required"] is True

    assert client.get("/api/projects").status_code == 401
    assert client.get("/api/youtube-upload/account").status_code == 401

    assert client.post("/api/auth/verify", headers={"X-Studio-Key": "wrong"}).status_code == 401
    assert client.post("/api/auth/verify", headers={"X-Studio-Key": "secret-pass-123"}).status_code == 200

    res = client.get(
        "/api/projects",
        headers={"X-Studio-Key": "secret-pass-123", "Origin": "https://studio.vercel.app"},
    )
    assert res.status_code == 200

    res_yt = client.get(
        "/api/youtube-upload/account",
        headers={"X-Studio-Key": "secret-pass-123", "Origin": "https://studio.vercel.app"},
    )
    assert res_yt.status_code == 200

    res_bad_origin = client.get(
        "/api/youtube-upload/account",
        headers={"X-Studio-Key": "secret-pass-123", "Origin": "https://evil.example"},
    )
    assert res_bad_origin.status_code == 403


def test_hf_sync_skips_cleanly_when_unconfigured(monkeypatch):
    monkeypatch.setattr(settings, "hf_persistence_repo", "")
    monkeypatch.setattr(settings, "hf_token", "")
    svc = HFDatasetSyncService()
    assert not svc.configured
    assert svc.restore_on_startup() == {"status": "skipped"}
    assert svc.sync_now() == {"synced": [], "reason": "not_configured"}
