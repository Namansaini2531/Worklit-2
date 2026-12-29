"""Tests for model-free manual step editor, workflow diffing, workflow store, and Phase 2 API."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from worklit.credentials import CredentialStore, InMemoryCredentialBackend
from worklit.db import WorklitDB
from worklit.editor import apply_manual_edit
from worklit.model_adapter import FakeModelAdapter
from worklit.models import SchemaValidationError, UnknownStepError
from worklit.server import create_app
from worklit.templates import get_template
from worklit.workflow_store import WorkflowStore


def test_manual_editor_works_without_any_model_and_highlights_new_permissions() -> None:
    wf = get_template("study_folder_organizer")
    assert wf["version"] == "1.0.0"

    updated, diff = apply_manual_edit(wf, {"action": "update_info", "name": "My Organizer"})
    assert updated["name"] == "My Organizer"
    assert updated["version"] == "1.0.1"
    assert diff["permissions"]["has_new_permissions"] is False

    updated2, _ = apply_manual_edit(updated, {"action": "set_allowed_domains", "domains": ["127.0.0.1:8099"]})
    updated3, diff3 = apply_manual_edit(
        updated2,
        {
            "action": "add_step",
            "step": {
                "id": "open_mock",
                "type": "browser_goto",
                "params": {"url": "http://127.0.0.1:8099/login"},
            },
        },
    )
    assert updated3["version"] == "1.1.0"
    assert diff3["permissions"]["has_new_permissions"] is True
    assert diff3["permissions"]["added"]["network_domains"] == ["127.0.0.1:8099"]

    # Reject unknown step type in manual editor too.
    with pytest.raises(UnknownStepError):
        apply_manual_edit(
            updated3,
            {"action": "add_step", "step": {"id": "bad", "type": "powershell", "params": {}}},
        )

    # Reorder & remove steps.
    ids = [s["id"] for s in updated3["steps"]]
    swapped = [ids[1], ids[0], *ids[2:]]
    reordered, r_diff = apply_manual_edit(updated3, {"action": "reorder_steps", "order": swapped})
    assert r_diff["reordered"] is True
    removed, rem_diff = apply_manual_edit(reordered, {"action": "remove_step", "step_id": "open_mock"})
    assert rem_diff["removed_steps"] == ["open_mock"]
    assert all(s["id"] != "open_mock" for s in removed["steps"])

    # Cannot delete the last remaining step.
    tiny = {**removed, "steps": [removed["steps"][0]]}
    with pytest.raises(SchemaValidationError):
        apply_manual_edit(tiny, {"action": "remove_step", "step_id": removed["steps"][0]["id"]})


def test_workflow_store_revalidates_on_load_and_blocks_tampering(tmp_path: Path) -> None:
    from worklit.config import WorklitPaths

    paths = WorklitPaths.from_root(tmp_path / "data").ensure_dirs()
    db = WorklitDB(paths.db_path)
    store = WorkflowStore(paths, db)

    saved = store.save(get_template("study_folder_organizer"))
    assert store.load(saved["id"])["id"] == saved["id"]

    # Tamper saved file on disk with an unknown step type; load() must refuse it.
    wf_file = paths.workflows / f"{saved['id']}.json"
    tampered = json.loads(wf_file.read_text(encoding="utf-8"))
    tampered["steps"].append(
        {
            "id": "evil",
            "type": "shell_exec",
            "params": {},
            "inputs": [],
            "outputs": [],
            "risk": "low",
            "requires_approval": False,
            "retry": 0,
            "repeat_safe": True,
        }
    )
    wf_file.write_text(json.dumps(tampered), encoding="utf-8")
    with pytest.raises(UnknownStepError):
        store.load(saved["id"])

    with pytest.raises(SchemaValidationError):
        store.load("../evil")


def test_phase2_api_endpoints_never_leak_keys(tmp_path: Path) -> None:
    creds = CredentialStore(backend=InMemoryCredentialBackend())
    draft = {
        "schema_version": "1.0",
        "id": "api_draft",
        "name": "API Draft",
        "version": "1.0.0",
        "description": "Scan lab folder.",
        "language": "en",
        "roles": {"lab_folder": {"description": "Lab", "kind": "folder", "required": True}},
        "allowed_domains": [],
        "steps": [
            {
                "id": "scan_1",
                "type": "scan_folder",
                "params": {"folder": "{lab_folder}"},
                "inputs": ["{lab_folder}"],
                "outputs": ["files"],
            }
        ],
    }
    fake = FakeModelAdapter(responses=[json.dumps(draft)])
    app = create_app(
        data_dir=str(tmp_path / "data"),
        launch_token="tok-p2",
        credentials=creds,
        model_adapter_override=fake,
    )
    client = TestClient(app)
    headers = {"X-Worklit-Token": "tok-p2"}

    # Templates work with no key.
    tpls = client.get("/api/templates", headers=headers)
    assert tpls.status_code == 200
    assert {"submission_assistant", "study_folder_organizer"} <= {t["id"] for t in tpls.json()["templates"]}

    # Save key -> never echoed back in response or status endpoint.
    secret_val = "sk-synthetic-secret-99999999"
    save_key = client.post("/api/providers/key", headers=headers, json={"provider": "groq", "api_key": secret_val})
    assert save_key.status_code == 200
    assert secret_val not in save_key.text
    status_resp = client.get("/api/providers/status", headers=headers)
    assert status_resp.status_code == 200
    assert secret_val not in status_resp.text
    groq_entry = next(p for p in status_resp.json()["providers"] if p["provider"] == "groq")
    assert groq_entry["has_api_key"] is True

    # Plan -> Save -> Manual edit -> List.
    planned = client.post("/api/workflows/plan", headers=headers, json={"prompt": "Scan my lab folder"})
    assert planned.status_code == 200
    wf = planned.json()["workflow"]
    saved = client.post("/api/workflows", headers=headers, json={"workflow": wf})
    assert saved.status_code == 200

    edited = client.post(
        f"/api/workflows/{wf['id']}/manual-edit",
        headers=headers,
        json={"action": "update_info", "name": "Renamed API Draft", "save": True},
    )
    assert edited.status_code == 200
    assert edited.json()["workflow"]["version"] == "1.0.1"
    assert edited.json()["workflow"]["name"] == "Renamed API Draft"
