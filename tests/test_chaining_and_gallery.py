"""Tests for workflow chaining (run_workflow), cycle prevention, approval gate, and Gallery API."""

from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi.testclient import TestClient

from worklit.catalogue import validate_and_compile_workflow
from worklit.config import WorklitPaths
from worklit.credentials import CredentialStore, InMemoryCredentialBackend
from worklit.db import WorklitDB
from worklit.runner import RunManager
from worklit.server import create_app
from worklit.templates import get_template
from worklit.workflow_store import WorkflowStore


def test_chain_organizer_output_becomes_submission_input_and_undo_restores(tmp_path: Path) -> None:
    paths = WorklitPaths.from_root(tmp_path / "data").ensure_dirs()
    db = WorklitDB(paths.db_path)
    store = WorkflowStore(paths, db)
    manager = RunManager(paths, db, store=store)

    allowed = tmp_path / "allowed"
    source = allowed / "messy"
    organized = allowed / "organized"
    staging = allowed / "staging"
    out = allowed / "out"
    for d in (source, organized, staging, out):
        d.mkdir(parents=True)
    raw_file = source / "lab1_report.txt"
    raw_file.write_text("synthetic chained lab report", encoding="utf-8")

    # Child 1 (Organizer-like): moves files from source_folder -> output_folder.
    child_org = validate_and_compile_workflow(
        {
            "schema_version": "1.0",
            "id": "mini_organizer",
            "name": "Mini Organizer",
            "version": "1.0.0",
            "description": "Moves files into output folder.",
            "language": "en",
            "roles": {
                "source_folder": {"description": "Source", "kind": "folder", "required": True},
                "output_folder": {"description": "Organized", "kind": "folder", "required": True},
            },
            "allowed_domains": [],
            "steps": [
                {
                    "id": "mv_1",
                    "type": "move",
                    "params": {"src": "{source_folder}", "dst_folder": "{output_folder}"},
                    "inputs": ["{source_folder}"],
                    "outputs": ["moved"],
                }
            ],
        },
        is_model_draft=True,
    )
    # Child 2 (Submission-like): reads child 1's output as lab_folder, copies renamed, zips!
    child_sub = validate_and_compile_workflow(
        {
            "schema_version": "1.0",
            "id": "mini_submission",
            "name": "Mini Submission",
            "version": "1.0.0",
            "description": "Copies renamed files and creates a zip.",
            "language": "en",
            "roles": {
                "lab_folder": {"description": "Lab files", "kind": "folder", "required": True},
                "staging_folder": {"description": "Staging", "kind": "folder", "required": True},
                "output_folder": {"description": "Final", "kind": "folder", "required": True},
            },
            "allowed_domains": [],
            "steps": [
                {
                    "id": "cp_1",
                    "type": "rename_copy",
                    "params": {"src": "{lab_folder}", "dst_folder": "{staging_folder}", "name_template": "{roll_no}_{orig}"},
                    "inputs": ["{lab_folder}"],
                    "outputs": ["copied"],
                },
                {
                    "id": "zp_1",
                    "type": "zip",
                    "params": {"src_folder": "{staging_folder}", "dst_zip": "{output_folder}/chained_bundle.zip"},
                    "inputs": ["step:cp_1.copied"],
                    "outputs": ["zip"],
                },
            ],
        },
        is_model_draft=True,
    )
    store.save(child_org)
    store.save(child_sub)

    parent_chain = validate_and_compile_workflow(
        {
            "schema_version": "1.0",
            "id": "parent_chain",
            "name": "Parent Chain",
            "version": "1.0.0",
            "description": "Chains mini_organizer into mini_submission.",
            "language": "en",
            "roles": {
                "source_folder": {"description": "Raw", "kind": "folder", "required": True},
                "organized_folder": {"description": "Bridge", "kind": "folder", "required": True},
                "staging_folder": {"description": "Staging", "kind": "folder", "required": True},
                "output_folder": {"description": "Out", "kind": "folder", "required": True},
            },
            "allowed_domains": [],
            "steps": [
                {
                    "id": "run_org",
                    "type": "run_workflow",
                    "params": {
                        "workflow_id": "mini_organizer",
                        "role_inputs": {
                            "source_folder": "{source_folder}",
                            "output_folder": "{organized_folder}",
                        },
                    },
                    "inputs": ["{source_folder}"],
                    "outputs": ["done_org"],
                },
                {
                    "id": "run_sub",
                    "type": "run_workflow",
                    "params": {
                        "workflow_id": "mini_submission",
                        "role_inputs": {
                            "lab_folder": "{organized_folder}",
                            "staging_folder": "{staging_folder}",
                            "output_folder": "{output_folder}",
                        },
                    },
                    "inputs": ["step:run_org.done_org"],
                    "outputs": ["done_sub"],
                },
            ],
        },
        is_model_draft=True,
    )

    async def _run_approved():
        rec = await manager.start_run(
            parent_chain,
            allowed_roots=[allowed],
            role_bindings={
                "source_folder": str(source),
                "organized_folder": str(organized),
                "staging_folder": str(staging),
                "output_folder": str(out),
            },
            dry_run=False,
            auto_approve_for_tests=True,
            roll_no="CS99",
        )
        return await manager.wait_for_run(rec.run_id)

    final = asyncio.run(_run_approved())
    assert final.status == "completed"
    assert not raw_file.exists()
    assert (organized / "lab1_report.txt").is_file()
    assert (staging / "CS99_lab1_report.txt").is_file()
    assert (out / "chained_bundle.zip").is_file()

    # Single unified Undo reverses BOTH chained workflows cleanly!
    summary = manager.undo(final.run_id, allowed_roots=[allowed])
    assert raw_file.is_file()
    assert not (organized / "lab1_report.txt").exists()
    assert not (staging / "CS99_lab1_report.txt").exists()
    assert not (out / "chained_bundle.zip").exists()
    assert len(summary.restored) == 1
    assert len(summary.trashed_created) == 2


def test_chain_cycle_and_decline_blocked(tmp_path: Path) -> None:
    paths = WorklitPaths.from_root(tmp_path / "data").ensure_dirs()
    db = WorklitDB(paths.db_path)
    store = WorkflowStore(paths, db)
    manager = RunManager(paths, db, store=store)
    allowed = tmp_path / "allowed"
    allowed.mkdir()

    self_chain = validate_and_compile_workflow(
        {
            "schema_version": "1.0",
            "id": "self_loop",
            "name": "Self Loop",
            "version": "1.0.0",
            "description": "Tries to call itself.",
            "language": "en",
            "roles": {"lab_folder": {"description": "Lab", "kind": "folder", "required": True}},
            "allowed_domains": [],
            "steps": [
                {
                    "id": "loop_1",
                    "type": "run_workflow",
                    "params": {"workflow_id": "self_loop", "role_inputs": {"lab_folder": "{lab_folder}"}},
                    "inputs": [],
                    "outputs": [],
                }
            ],
        },
        is_model_draft=True,
    )
    store.save(self_chain)

    async def _run_cycle():
        rec = await manager.start_run(
            self_chain,
            allowed_roots=[allowed],
            role_bindings={"lab_folder": str(allowed)},
            auto_approve_for_tests=True,
        )
        return await manager.wait_for_run(rec.run_id)

    res = asyncio.run(_run_cycle())
    assert res.status == "failed"
    assert "cycle" in (res.error or "").lower()

    # Declining approval cancels without executing child.
    async def _run_decline():
        rec = await manager.start_run(
            self_chain,
            allowed_roots=[allowed],
            role_bindings={"lab_folder": str(allowed)},
            auto_approve_for_tests=False,
        )
        return await manager.wait_for_run(rec.run_id)

    declined = asyncio.run(_run_decline())
    assert declined.status == "cancelled"


def test_gallery_templates_compile_and_serve_categories(tmp_path: Path) -> None:
    app = create_app(
        data_dir=str(tmp_path / "data"),
        launch_token="gal-tok",
        credentials=CredentialStore(backend=InMemoryCredentialBackend()),
    )
    client = TestClient(app)
    resp = client.get("/api/templates", headers={"X-Worklit-Token": "gal-tok"})
    assert resp.status_code == 200
    items = resp.json()["templates"]
    assert len(items) == 4
    assert all("category" in item for item in items)
    chain_wf = get_template("organizer_to_submission")
    assert chain_wf["steps"][0]["requires_approval"] is True
    assert chain_wf["steps"][1]["requires_approval"] is True
