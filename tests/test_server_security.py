"""Tests for FastAPI loopback token auth, Origin checks, and SQLite secret guard."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from worklit.db import WorklitDB
from worklit.models import SecretViolationError
from worklit.server import create_app


def test_server_requires_token_and_checks_origin(tmp_path: Path) -> None:
    app = create_app(data_dir=str(tmp_path / "data"), port=8765, launch_token="test-token-123")
    client = TestClient(app)

    assert client.get("/api/health").status_code == 200
    assert client.get("/api/catalogue").status_code == 401
    assert client.get("/api/catalogue", headers={"X-Worklit-Token": "wrong"}).status_code == 401

    ok_resp = client.get(
        "/api/catalogue",
        headers={"X-Worklit-Token": "test-token-123", "Origin": "http://127.0.0.1:8765"},
    )
    assert ok_resp.status_code == 200
    assert len(ok_resp.json()["steps"]) == 18

    evil_origin = client.get(
        "/api/catalogue",
        headers={"X-Worklit-Token": "test-token-123", "Origin": "https://evil.example.com"},
    )
    assert evil_origin.status_code == 403

    null_origin = client.get(
        "/api/catalogue",
        headers={"X-Worklit-Token": "test-token-123", "Origin": "null"},
    )
    assert null_origin.status_code == 403


def test_validate_endpoint_rejects_unknown_step(tmp_path: Path) -> None:
    app = create_app(data_dir=str(tmp_path / "data"), port=8765, launch_token="tok")
    client = TestClient(app)
    resp = client.post(
        "/api/workflows/validate",
        headers={"X-Worklit-Token": "tok"},
        json={
            "is_model_draft": True,
            "workflow": {
                "schema_version": "1.0",
                "id": "bad",
                "name": "Bad",
                "version": "1.0.0",
                "description": "",
                "language": "en",
                "roles": {},
                "allowed_domains": [],
                "steps": [{"id": "s1", "type": "exec_cmd", "params": {}, "inputs": [], "outputs": []}],
            },
        },
    )
    assert resp.status_code == 422
    assert "exec_cmd" in resp.json()["detail"]


def test_db_persists_metadata_and_refuses_secrets(tmp_path: Path) -> None:
    db = WorklitDB(tmp_path / "worklit.db")
    db.upsert_workflow(
        workflow_id="demo_1",
        name="Demo",
        version="1.0.0",
        max_risk="high",
        source="template",
        path="workflows/demo_1.json",
    )
    assert db.list_workflows()[0]["id"] == "demo_1"

    db.set_setting("language", "hi")
    assert db.get_setting("language") == "hi"

    for bad_key in ("gemini_api_key", "user_password", "session_token", "portal_cookie"):
        with pytest.raises(SecretViolationError):
            db.set_setting(bad_key, "never-store")
