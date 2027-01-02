"""Tests for safe Trigger -> Action engine (manual, interval, daily, file_watch, sandbox, approval)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from worklet.catalogue import validate_and_compile_workflow
from worklet.config import WorkletPaths
from worklet.credentials import CredentialStore, InMemoryCredentialBackend
from worklet.db import WorkletDB
from worklet.models import SandboxError, SchemaValidationError
from worklet.runner import RunManager
from worklet.server import create_app
from worklet.triggers import TriggerEngine
from worklet.workflow_store import WorkflowStore


def _make_env(tmp_path: Path):
    paths = WorkletPaths.from_root(tmp_path / "data").ensure_dirs()
    db = WorkletDB(paths.db_path)
    store = WorkflowStore(paths, db)
    runner = RunManager(paths, db, store=store)
    engine = TriggerEngine(db, store, runner)

    allowed = tmp_path / "allowed"
    inbox = allowed / "inbox"
    out = allowed / "out"
    inbox.mkdir(parents=True)
    out.mkdir(parents=True)
    db.set_setting("allowed_folders", [str(allowed)])

    wf = validate_and_compile_workflow(
        {
            "schema_version": "1.0",
            "id": "wf_trg_demo",
            "name": "Trigger Demo",
            "version": "1.0.0",
            "description": "Scan inbox and write report.",
            "language": "en",
            "roles": {
                "inbox": {"description": "Watched inbox", "kind": "folder", "required": True},
                "output_folder": {"description": "Output", "kind": "folder", "required": True},
            },
            "allowed_domains": [],
            "steps": [
                {
                    "id": "scan_1",
                    "type": "scan_folder",
                    "params": {"folder": "{inbox}", "recursive": False},
                    "inputs": ["{inbox}"],
                    "outputs": ["files"],
                },
                {
                    "id": "apr_1",
                    "type": "approval",
                    "params": {"prompt": "Proceed?", "default": False},
                    "inputs": [],
                    "outputs": [],
                },
            ],
        },
        is_model_draft=True,
    )
    store.save(wf)
    return db, runner, engine, allowed, inbox, out


def test_trigger_defaults_paused_and_dry_run_and_blocks_outside_sandbox(tmp_path: Path) -> None:
    db, _runner, engine, allowed, inbox, out = _make_env(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()

    with pytest.raises(SandboxError):
        engine.create_trigger(
            name="Bad watch",
            workflow_id="wf_trg_demo",
            trigger_type="file_watch",
            config={"folder": str(outside), "pattern": "*.pdf"},
        )

    with pytest.raises(SchemaValidationError):
        engine.create_trigger(
            name="Bad pattern",
            workflow_id="wf_trg_demo",
            trigger_type="file_watch",
            config={"folder": str(inbox), "pattern": "../*.pdf"},
        )

    created = engine.create_trigger(
        name="Safe watch",
        workflow_id="wf_trg_demo",
        trigger_type="file_watch",
        config={"folder": str(inbox), "pattern": "*.pdf"},
        role_bindings={"inbox": str(inbox), "output_folder": str(out)},
    )
    assert created["enabled"] is False
    assert created["dry_run"] is True
    assert created["fire_count"] == 0
    assert db.get_trigger(created["trigger_id"]) is not None


def test_interval_and_daily_triggers_fire_without_duplicating(tmp_path: Path) -> None:
    _db, runner, engine, _allowed, inbox, out = _make_env(tmp_path)

    async def _run():
        base = datetime.now(timezone.utc)
        trg_int = engine.create_trigger(
            name="Every 5m",
            workflow_id="wf_trg_demo",
            trigger_type="interval",
            config={"every_minutes": 5},
            role_bindings={"inbox": str(inbox), "output_folder": str(out)},
            enabled=True,
            dry_run=True,
            cooldown_s=60,
        )
        # Immediately after creation -> not due yet.
        assert await engine.evaluate_once(now=base) == []
        # After 6 minutes -> fires once.
        res1 = await engine.evaluate_once(now=base + timedelta(minutes=6))
        assert len(res1) == 1
        assert res1[0]["trigger"]["trigger_id"] == trg_int["trigger_id"]
        await runner.wait_for_run(res1[0]["run"]["run_id"])
        # 2 minutes later -> cooldown + interval prevent re-fire.
        assert await engine.evaluate_once(now=base + timedelta(minutes=8)) == []

        # Daily trigger at local HH:MM fires once per day.
        local_now = datetime.now().astimezone()
        hhmm = local_now.strftime("%H:%M")
        trg_day = engine.create_trigger(
            name="Daily check",
            workflow_id="wf_trg_demo",
            trigger_type="daily",
            config={"at_time": hhmm},
            role_bindings={"inbox": str(inbox), "output_folder": str(out)},
            enabled=True,
            dry_run=True,
        )
        d1 = await engine.evaluate_once(now=local_now)
        assert any(item["trigger"]["trigger_id"] == trg_day["trigger_id"] for item in d1)
        for item in d1:
            await runner.wait_for_run(item["run"]["run_id"])
        # Second eval same day -> does NOT re-fire!
        d2 = await engine.evaluate_once(now=local_now + timedelta(seconds=30))
        assert all(item["trigger"]["trigger_id"] != trg_day["trigger_id"] for item in d2)

    asyncio.run(_run())


def test_file_watch_ignores_existing_and_sensitive_and_live_fire_keeps_approval(tmp_path: Path) -> None:
    _db, runner, engine, _allowed, inbox, out = _make_env(tmp_path)
    (inbox / "existing.txt").write_text("already here", encoding="utf-8")

    async def _run():
        trg = engine.create_trigger(
            name="Watch txt",
            workflow_id="wf_trg_demo",
            trigger_type="file_watch",
            config={"folder": str(inbox), "pattern": "*"},
            role_bindings={"inbox": str(inbox), "output_folder": str(out)},
            enabled=True,
            dry_run=False,  # Live run -> MUST still pause at approval!
            cooldown_s=15,
        )
        # Baseline existing file does not fire.
        assert await engine.evaluate_once() == []

        # Adding .env sensitive file must NOT trigger!
        (inbox / ".env").write_text("DEMO=synthetic", encoding="utf-8")
        assert await engine.evaluate_once() == []

        # Adding a new normal file triggers ONCE and pauses at approval gate!
        (inbox / "new_notes.txt").write_text("synthetic notes", encoding="utf-8")
        fired = await engine.evaluate_once()
        assert len(fired) == 1
        assert fired[0]["trigger"]["trigger_id"] == trg["trigger_id"]
        run_id = fired[0]["run"]["run_id"]
        rec, _journal = runner.get_run(run_id)
        for _ in range(50):
            if rec.pending_approval is not None:
                break
            await asyncio.sleep(0.01)
        assert rec.pending_approval is not None
        assert rec.pending_approval.approved is False
        runner.resolve_approval(run_id, rec.pending_approval.approval_id, approved=False)
        final = await runner.wait_for_run(run_id)
        assert final.status == "cancelled"

    asyncio.run(_run())


def test_triggers_api_crud_toggle_and_fire(tmp_path: Path) -> None:
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    app = create_app(
        data_dir=str(tmp_path / "data"),
        launch_token="trg-tok",
        credentials=CredentialStore(backend=InMemoryCredentialBackend()),
    )
    client = TestClient(app)
    h = {"X-Worklet-Token": "trg-tok"}
    assert client.post("/api/settings", headers=h, json={"allowed_folders": [str(allowed)]}).status_code == 200
    assert client.post("/api/gallery/install/study_folder_organizer", headers=h).status_code == 200

    created = client.post(
        "/api/triggers",
        headers=h,
        json={
            "name": "Hourly Organizer",
            "workflow_id": "study_folder_organizer",
            "trigger_type": "interval",
            "config": {"every_minutes": 60},
            "dry_run": True,
        },
    )
    assert created.status_code == 200
    tid = created.json()["trigger"]["trigger_id"]
    assert created.json()["trigger"]["enabled"] is False

    toggled = client.post(f"/api/triggers/{tid}/toggle", headers=h, json={"enabled": True})
    assert toggled.status_code == 200 and toggled.json()["trigger"]["enabled"] is True

    fired = client.post(f"/api/triggers/{tid}/fire", headers=h)
    assert fired.status_code == 200
    assert fired.json()["trigger"]["fire_count"] == 1

    listed = client.get("/api/triggers", headers=h)
    assert len(listed.json()["triggers"]) == 1

    assert client.delete(f"/api/triggers/{tid}", headers=h).status_code == 200
    assert client.get("/api/triggers", headers=h).json()["triggers"] == []
