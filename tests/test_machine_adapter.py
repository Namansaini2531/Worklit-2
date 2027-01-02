"""Tests for the deterministic offline machine adapter (Layer 1 — zero AI, zero mutation)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

from fastapi.testclient import TestClient

from worklet.credentials import CredentialStore, InMemoryCredentialBackend
from worklet.machine_adapter import adapt_workflow_for_machine
from worklet.packager import export_kitbag
from worklet.server import create_app
from worklet.templates import get_template


def test_known_folder_onedrive_redirect_and_no_workflow_mutation(tmp_path: Path) -> None:
    onedrive_root = tmp_path / "OneDrive"
    downloads = onedrive_root / "Downloads"
    docs = onedrive_root / "Documents"
    downloads.mkdir(parents=True)
    docs.mkdir(parents=True)

    wf = get_template("study_folder_organizer")
    original = copy.deepcopy(wf)
    fake_profile = {
        "os": "Windows",
        "windows_release": "11",
        "ram_total_gb": 16.0,
        "browsers": [{"name": "Microsoft Edge", "path": "msedge.exe"}],
        "model_profile": {"suggested_local_model": "qwen2.5:7b-instruct"},
    }
    fake_known = {
        "downloads": {"path": str(downloads), "exists": True, "onedrive_redirected": True},
        "documents": {"path": str(docs), "exists": True, "onedrive_redirected": True},
    }

    result = adapt_workflow_for_machine(
        wf,
        allowed_folders=[str(onedrive_root)],
        local_only=True,
        system_profile=fake_profile,
        known_folders=fake_known,
    )
    assert result["mode"] == "deterministic"
    assert result["workflow_mutated"] is False
    assert wf == original
    assert result["role_resolutions"]["source_folder"]["source"] == "known_folder"
    assert result["role_resolutions"]["source_folder"]["onedrive_redirected"] is True
    assert result["suggested_bindings"]["source_folder"] == str(downloads.resolve())
    assert result["suggested_bindings"]["output_folder"] == str(docs.resolve())
    assert any("Local-only" in w for w in result["warnings"])


def test_known_folder_outside_sandbox_never_bypasses_and_missing_edge_warns(tmp_path: Path) -> None:
    outside_dl = tmp_path / "outside_downloads"
    outside_dl.mkdir()
    allowed = tmp_path / "allowed_only"
    allowed.mkdir()

    wf = get_template("submission_assistant")
    fake_profile = {
        "os": "Windows",
        "windows_release": "11",
        "ram_total_gb": 8.0,
        "browsers": [],
        "model_profile": {"suggested_local_model": "qwen2.5:3b-instruct"},
    }
    fake_known = {
        "downloads": {"path": str(outside_dl), "exists": True, "onedrive_redirected": False},
        "documents": {"path": str(outside_dl), "exists": True, "onedrive_redirected": False},
    }

    result = adapt_workflow_for_machine(
        wf,
        allowed_folders=[str(allowed)],
        system_profile=fake_profile,
        known_folders=fake_known,
    )
    # Never binds outside allowed_folders!
    assert result["suggested_bindings"]["lab_folder"] == str(allowed)
    assert result["role_resolutions"]["lab_folder"]["source"] == "fallback_allowed"
    assert any("Edge was not detected" in w for w in result["warnings"])
    assert any("127.0.0.1:8099" in w for w in result["warnings"])


def test_renamed_folder_matched_deterministically_by_step_hints(tmp_path: Path) -> None:
    allowed = tmp_path / "allowed"
    renamed = allowed / "CS2027_Lab_Submissions_Renamed"
    other = allowed / "photos"
    renamed.mkdir(parents=True)
    other.mkdir(parents=True)
    (renamed / "lab1_report.txt").write_text("synthetic report", encoding="utf-8")
    (renamed / "lab1_code.py").write_text("print(1)", encoding="utf-8")
    (other / "holiday.png").write_bytes(b"png")

    wf = get_template("submission_assistant")
    result = adapt_workflow_for_machine(
        wf,
        allowed_folders=[str(allowed)],
        system_profile={"os": "Windows", "windows_release": "11", "ram_total_gb": 16.0, "browsers": []},
        known_folders={},
    )
    lab_res = result["role_resolutions"]["lab_folder"]
    assert lab_res["source"] == "ranked_folder"
    assert Path(lab_res["path"]).resolve() == renamed.resolve()


def test_import_stage_and_adapt_api_include_machine_adaptation(tmp_path: Path) -> None:
    allowed = tmp_path / "pc_allowed"
    lab = allowed / "CS2027_Lab_Renamed"
    lab.mkdir(parents=True)
    (lab / "lab1_report.txt").write_text("synthetic", encoding="utf-8")
    (lab / "lab1_code.py").write_text("print(1)", encoding="utf-8")

    pkg = tmp_path / "submission_assistant.worklet"
    export_kitbag(get_template("submission_assistant"), pkg)

    app = create_app(
        data_dir=str(tmp_path / "data"),
        launch_token="adapt-tok",
        credentials=CredentialStore(backend=InMemoryCredentialBackend()),
    )
    client = TestClient(app)
    h = {"X-Worklet-Token": "adapt-tok"}
    assert client.post("/api/settings", headers=h, json={"allowed_folders": [str(allowed)]}).status_code == 200

    staged = client.post(
        "/api/packages/import/stage",
        headers=h,
        files={"file": ("submission_assistant.worklet", pkg.read_bytes(), "application/zip")},
    )
    assert staged.status_code == 200
    body = staged.json()
    assert body["machine_adaptation"]["mode"] == "deterministic"
    assert body["machine_adaptation"]["workflow_mutated"] is False
    assert Path(body["suggested_bindings"]["lab_folder"]).resolve() == lab.resolve()

    adapt_resp = client.post(
        "/api/context/adapt-workflow",
        headers=h,
        json={"workflow": json.loads(json.dumps(get_template("submission_assistant")))},
    )
    assert adapt_resp.status_code == 200
    assert adapt_resp.json()["mode"] == "deterministic"
