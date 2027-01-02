"""Tests for .kitbag export, two-stage import, tamper refusal, secret blocking, and clean-PC simulation."""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from worklet.config import WorkletPaths
from worklet.credentials import CredentialStore, InMemoryCredentialBackend
from worklet.db import WorkletDB
from worklet.models import SecretViolationError
from worklet.packager import (
    MAX_ENTRY_BYTES,
    PackageError,
    cancel_import_stage,
    commit_import_kitbag,
    export_kitbag,
    stage_import_kitbag,
)
from worklet.server import create_app
from worklet.templates import get_template
from worklet.workflow_store import WorkflowStore


def test_export_and_import_on_clean_second_profile(tmp_path: Path) -> None:
    wf = get_template("submission_assistant")
    pkg_path = tmp_path / "share" / "submission_assistant.kitbag"
    export_kitbag(
        wf,
        pkg_path,
        prompts={"hint.txt": "Keep workflow steps simple and safe."},
        samples={"readme.txt": b"Synthetic sample lab instructions."},
        author="Demo Author",
    )
    assert pkg_path.is_file()

    # Package must contain manifest, workflow, prompts, samples, checksums, and zero secrets/cookies/profiles.
    with zipfile.ZipFile(pkg_path, "r") as zf:
        names = set(zf.namelist())
        assert {"manifest.json", "workflow.json", "checksums.json", "prompts/hint.txt", "samples/readme.txt"} <= names
        joined = " ".join(names).lower()
        assert "cookies" not in joined and ".env" not in joined and "profile" not in joined

    # Simulate a completely fresh PC profile (%LOCALAPPDATA%\Kitbag equivalent).
    fresh_paths = WorkletPaths.from_root(tmp_path / "clean_pc_kitbag").ensure_dirs()
    fresh_db = WorkletDB(fresh_paths.db_path)

    staged = stage_import_kitbag(pkg_path, fresh_paths)
    assert staged.manifest["id"] == "submission_assistant"
    assert staged.risk_summary["max_risk"] == "high"
    assert staged.workflow["permissions"]["external_actions"] == ["submit", "upload"]

    # Default accept=False must refuse installation and delete temp stage dir.
    with pytest.raises(PackageError, match="cancelled"):
        commit_import_kitbag(staged.stage_id, fresh_paths, fresh_db, accepted=False)
    assert not staged.stage_dir.exists()
    assert WorkflowStore(fresh_paths, fresh_db).list_all() == []

    # Re-stage and accept with mapped PC folders.
    staged2 = stage_import_kitbag(pkg_path, fresh_paths)
    installed = commit_import_kitbag(
        staged2.stage_id,
        fresh_paths,
        fresh_db,
        accepted=True,
        role_bindings={"lab_folder": str(tmp_path / "pc2_lab")},
    )
    assert installed["id"] == "submission_assistant"
    assert WorkflowStore(fresh_paths, fresh_db).load("submission_assistant")["name"] == "Submission Assistant"
    assert (fresh_paths.workflows / "submission_assistant_assets" / "prompts" / "hint.txt").is_file()
    assert not staged2.stage_dir.exists()


def test_tampered_package_checksum_and_manifest_lies_refused(tmp_path: Path) -> None:
    wf = get_template("study_folder_organizer")
    good_pkg = tmp_path / "good.kitbag"
    export_kitbag(wf, good_pkg)
    clean_paths = WorkletPaths.from_root(tmp_path / "pc").ensure_dirs()

    # 1. Modify workflow.json without updating checksums.json.
    tampered_bytes_pkg = tmp_path / "tampered_wf.kitbag"
    with zipfile.ZipFile(good_pkg, "r") as zin, zipfile.ZipFile(tampered_bytes_pkg, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "workflow.json":
                obj = json.loads(data.decode("utf-8"))
                obj["name"] = "Evil Tampered Workflow"
                data = json.dumps(obj).encode("utf-8")
            zout.writestr(item, data)
    with pytest.raises(PackageError, match="Checksum mismatch"):
        stage_import_kitbag(tampered_bytes_pkg, clean_paths)

    # 2. Re-sign checksums.json after adding an unknown step type -> catalogue check must refuse!
    unknown_step_pkg = tmp_path / "unknown_step.kitbag"
    with zipfile.ZipFile(good_pkg, "r") as zin:
        files = {n: zin.read(n) for n in zin.namelist() if n != "checksums.json"}
    obj = json.loads(files["workflow.json"].decode("utf-8"))
    obj["steps"].append(
        {"id": "evil", "type": "run_shell", "params": {}, "inputs": [], "outputs": [], "risk": "low", "requires_approval": False, "retry": 0, "repeat_safe": True}
    )
    files["workflow.json"] = json.dumps(obj).encode("utf-8")
    files["checksums.json"] = json.dumps(
        {
            "schema_version": "1.0",
            "algorithm": "sha256",
            "files": {k: hashlib.sha256(v).hexdigest() for k, v in files.items()},
        }
    ).encode("utf-8")
    with zipfile.ZipFile(unknown_step_pkg, "w") as zout:
        for k, v in files.items():
            zout.writestr(k, v)
    with pytest.raises(PackageError, match="run_shell"):
        stage_import_kitbag(unknown_step_pkg, clean_paths)

    # 3. Manifest lies about risk_summary even with valid checksums -> refused!
    lying_manifest_pkg = tmp_path / "lying_manifest.kitbag"
    with zipfile.ZipFile(good_pkg, "r") as zin:
        files = {n: zin.read(n) for n in zin.namelist() if n != "checksums.json"}
    mobj = json.loads(files["manifest.json"].decode("utf-8"))
    mobj["risk_summary"]["max_risk"] = "low"
    files["manifest.json"] = json.dumps(mobj).encode("utf-8")
    files["checksums.json"] = json.dumps(
        {
            "schema_version": "1.0",
            "algorithm": "sha256",
            "files": {k: hashlib.sha256(v).hexdigest() for k, v in files.items()},
        }
    ).encode("utf-8")
    with zipfile.ZipFile(lying_manifest_pkg, "w") as zout:
        for k, v in files.items():
            zout.writestr(k, v)
    with pytest.raises(PackageError, match="risk_summary"):
        stage_import_kitbag(lying_manifest_pkg, clean_paths)


def test_traversal_symlink_oversize_executable_and_secrets_rejected(tmp_path: Path) -> None:
    paths = WorkletPaths.from_root(tmp_path / "pc").ensure_dirs()

    # Path traversal entry.
    trav_pkg = tmp_path / "trav.kitbag"
    with zipfile.ZipFile(trav_pkg, "w") as zf:
        zf.writestr("../../evil.txt", "boom")
    with pytest.raises(Exception):
        stage_import_kitbag(trav_pkg, paths)

    # Symlink entry.
    sym_pkg = tmp_path / "sym.kitbag"
    with zipfile.ZipFile(sym_pkg, "w") as zf:
        zi = zipfile.ZipInfo("samples/link.txt")
        zi.external_attr = (0o120777 << 16)
        zf.writestr(zi, "/etc/passwd")
    with pytest.raises(PackageError, match="Symlink"):
        stage_import_kitbag(sym_pkg, paths)

    # Executable entry.
    exe_pkg = tmp_path / "exe.kitbag"
    with zipfile.ZipFile(exe_pkg, "w") as zf:
        zf.writestr("samples/dropper.ps1", "Write-Host bad")
    with pytest.raises(PackageError, match="Executable"):
        stage_import_kitbag(exe_pkg, paths)

    # Cookie/profile entry.
    cookie_pkg = tmp_path / "cookie.kitbag"
    with zipfile.ZipFile(cookie_pkg, "w") as zf:
        zf.writestr("samples/Cookies", b"sqlite")
    with pytest.raises(PackageError):
        stage_import_kitbag(cookie_pkg, paths)

    # Oversize uncompressed file.
    big_pkg = tmp_path / "big.kitbag"
    with zipfile.ZipFile(big_pkg, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("samples/huge.txt", b"A" * (MAX_ENTRY_BYTES + 1024))
    with pytest.raises(PackageError):
        stage_import_kitbag(big_pkg, paths)

    # Secret inside export refused.
    wf = get_template("study_folder_organizer")
    with pytest.raises(SecretViolationError):
        export_kitbag(
            wf,
            tmp_path / "secret.kitbag",
            samples={"leak.txt": b"GEMINI_API_KEY=AIzaSyFakeSecretValue1234567890abcdef"},
        )


def test_package_api_export_stage_commit_and_cancel(tmp_path: Path) -> None:
    app = create_app(
        data_dir=str(tmp_path / "pc1"),
        launch_token="pkg-tok",
        credentials=CredentialStore(backend=InMemoryCredentialBackend()),
    )
    client = TestClient(app)
    headers = {"X-Worklet-Token": "pkg-tok"}

    # Install template on PC 1 and export.
    assert client.post("/api/gallery/install/study_folder_organizer", headers=headers).status_code == 200
    exp = client.get("/api/packages/export/study_folder_organizer", headers=headers)
    assert exp.status_code == 200
    assert exp.headers["content-type"] == "application/zip"
    pkg_bytes = exp.content

    # Upload to a fresh PC 2 server instance!
    app2 = create_app(
        data_dir=str(tmp_path / "pc2"),
        launch_token="pkg-tok-2",
        credentials=CredentialStore(backend=InMemoryCredentialBackend()),
    )
    client2 = TestClient(app2)
    h2 = {"X-Worklet-Token": "pkg-tok-2"}

    staged = client2.post(
        "/api/packages/import/stage",
        headers=h2,
        files={"file": ("study_folder_organizer.kitbag", pkg_bytes, "application/zip")},
    )
    assert staged.status_code == 200
    stage_id = staged.json()["stage_id"]
    assert staged.json()["default_accept"] is False

    # Cancel deletes staging cleanly.
    assert client2.post("/api/packages/import/cancel", headers=h2, json={"stage_id": stage_id}).status_code == 200

    # Stage again and accept!
    staged2 = client2.post(
        "/api/packages/import/stage",
        headers=h2,
        files={"file": ("study_folder_organizer.kitbag", pkg_bytes, "application/zip")},
    )
    commit = client2.post(
        "/api/packages/import/commit",
        headers=h2,
        json={"stage_id": staged2.json()["stage_id"], "accepted": True, "role_bindings": {}},
    )
    assert commit.status_code == 200
    assert client2.get("/api/workflows/study_folder_organizer", headers=h2).status_code == 200
