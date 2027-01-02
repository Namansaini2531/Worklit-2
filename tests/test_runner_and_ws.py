"""Tests for workflow runner, dry run, live approval wait, WebSocket progress, and SPA token injection."""

from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi.testclient import TestClient

from worklet.catalogue import validate_and_compile_workflow
from worklet.config import WorkletPaths
from worklet.credentials import CredentialStore, InMemoryCredentialBackend
from worklet.db import WorkletDB
from worklet.fs_ops import sha256_file
from worklet.runner import RunManager
from worklet.server import create_app


def _sample_file_workflow(*, include_approval: bool = False) -> dict:
    steps: list[dict] = [
        {
            "id": "scan_1",
            "type": "scan_folder",
            "params": {"folder": "{lab_folder}", "recursive": True},
            "inputs": ["{lab_folder}"],
            "outputs": ["files"],
        },
        {
            "id": "copy_1",
            "type": "rename_copy",
            "params": {"src": "{lab_folder}", "dst_folder": "{output_folder}", "name_template": "{roll_no}_{orig}"},
            "inputs": ["step:scan_1.files"],
            "outputs": ["copied"],
        },
    ]
    if include_approval:
        steps.append(
            {
                "id": "approve_1",
                "type": "approval",
                "params": {"prompt": "Write report file?", "default": False},
                "inputs": [],
                "outputs": ["ok"],
            }
        )
    steps.append(
        {
            "id": "report_1",
            "type": "write_report",
            "params": {"dst_path": "{output_folder}/summary.md", "format": "md", "title": "Lab Summary"},
            "inputs": [],
            "outputs": ["report"],
        }
    )
    return validate_and_compile_workflow(
        {
            "schema_version": "1.0",
            "id": "wf_runner_test",
            "name": "Runner Test",
            "version": "1.0.0",
            "description": "Scan, copy, optional approve, report.",
            "language": "en",
            "roles": {
                "lab_folder": {"description": "Lab files", "kind": "folder", "required": True},
                "output_folder": {"description": "Output files", "kind": "folder", "required": True},
            },
            "allowed_domains": [],
            "steps": steps,
        },
        is_model_draft=True,
    )


def test_runner_dry_run_changes_nothing(tmp_path: Path) -> None:
    paths = WorkletPaths.from_root(tmp_path / "data").ensure_dirs()
    db = WorkletDB(paths.db_path)
    manager = RunManager(paths, db)
    allowed = tmp_path / "allowed"
    lab = allowed / "lab"
    out = allowed / "out"
    lab.mkdir(parents=True)
    out.mkdir(parents=True)
    src = lab / "notes.txt"
    src.write_text("synthetic notes", encoding="utf-8")
    before_hash = sha256_file(src)

    async def _run() -> str:
        rec = await manager.start_run(
            _sample_file_workflow(include_approval=False),
            allowed_roots=[allowed],
            role_bindings={"lab_folder": str(lab), "output_folder": str(out)},
            dry_run=True,
            roll_no="CS42",
        )
        final = await manager.wait_for_run(rec.run_id)
        return final.status

    assert asyncio.run(_run()) == "completed"
    assert sha256_file(src) == before_hash
    assert list(out.iterdir()) == []


def test_runner_apply_and_undo_with_decline_default(tmp_path: Path) -> None:
    paths = WorkletPaths.from_root(tmp_path / "data").ensure_dirs()
    db = WorkletDB(paths.db_path)
    manager = RunManager(paths, db)
    allowed = tmp_path / "allowed"
    lab = allowed / "lab"
    out = allowed / "out"
    lab.mkdir(parents=True)
    out.mkdir(parents=True)
    src = lab / "report.txt"
    src.write_text("lab report synthetic", encoding="utf-8")

    # Declining approval stops before writing summary.md.
    async def _decline_flow() -> tuple[str, Path]:
        rec = await manager.start_run(
            _sample_file_workflow(include_approval=True),
            allowed_roots=[allowed],
            role_bindings={"lab_folder": str(lab), "output_folder": str(out)},
            dry_run=False,
            roll_no="CS42",
        )
        for _ in range(50):
            if rec.pending_approval is not None:
                break
            await asyncio.sleep(0.01)
        assert rec.pending_approval is not None
        assert rec.pending_approval.approved is False
        manager.resolve_approval(rec.run_id, rec.pending_approval.approval_id, approved=False)
        final = await manager.wait_for_run(rec.run_id)
        return final.status, out / "summary.md"

    status, report_path = asyncio.run(_decline_flow())
    assert status == "cancelled"
    assert not report_path.exists()
    assert (out / "CS42_report.txt").exists()


def test_websocket_auth_origin_and_spa_token_injection(tmp_path: Path) -> None:
    fake_dist = tmp_path / "dist"
    fake_dist.mkdir()
    (fake_dist / "index.html").write_text(
        "<!doctype html><html><head><title>Worklet</title></head><body>ok</body></html>",
        encoding="utf-8",
    )

    app = create_app(
        data_dir=str(tmp_path / "data"),
        port=8765,
        launch_token="ws-secret-tok",
        credentials=CredentialStore(backend=InMemoryCredentialBackend()),
        frontend_dist=fake_dist,
    )
    client = TestClient(app)
    headers = {"X-Worklet-Token": "ws-secret-tok"}

    # SPA injects token meta tag and disables caching.
    spa = client.get("/")
    assert spa.status_code == 200
    assert 'name="worklet-token" content="ws-secret-tok"' in spa.text
    assert spa.headers.get("cache-control") == "no-store"
    assert spa.headers.get("x-frame-options") == "DENY"

    # Settings, Gallery install, and maintenance endpoints work.
    allowed = tmp_path / "allowed"
    lab = allowed / "lab"
    out = allowed / "out"
    lab.mkdir(parents=True)
    out.mkdir(parents=True)
    (lab / "lab_demo.txt").write_text("synthetic", encoding="utf-8")

    s_resp = client.post(
        "/api/settings",
        headers=headers,
        json={"allowed_folders": [str(allowed)], "browser_mode": "auto", "language": "hi"},
    )
    assert s_resp.status_code == 200
    assert s_resp.json()["language"] == "hi"

    inst = client.post("/api/gallery/install/study_folder_organizer", headers=headers)
    assert inst.status_code == 200

    # Start dry run and connect over WebSocket with valid token.
    start = client.post(
        "/api/runs/start",
        headers=headers,
        json={
            "workflow": _sample_file_workflow(include_approval=False),
            "role_bindings": {"lab_folder": str(lab), "output_folder": str(out)},
            "dry_run": True,
        },
    )
    assert start.status_code == 200
    run_id = start.json()["run_id"]

    # Wrong token on WebSocket must close with 1008.
    with pytest_raises_ws_close(1008):
        with client.websocket_connect(f"/ws/runs/{run_id}?token=bad-token"):
            pass

    # Valid token receives snapshot + events.
    with client.websocket_connect(f"/ws/runs/{run_id}?token=ws-secret-tok") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "snapshot"
        assert msg["run"]["run_id"] == run_id

    # Clear logs & empty trash succeed.
    assert client.post("/api/maintenance/clear-logs", headers=headers).status_code == 200
    assert client.post("/api/maintenance/empty-trash", headers=headers).status_code == 200


class pytest_raises_ws_close:
    def __init__(self, expected_code: int) -> None:
        self.expected_code = expected_code

    def __enter__(self) -> None:
        return None

    def __exit__(self, exc_type, exc_val, _tb) -> bool:
        from starlette.websockets import WebSocketDisconnect

        assert exc_type is WebSocketDisconnect and exc_val.code == self.expected_code
        return True


def _sample_browser_only_workflow() -> dict:
    return validate_and_compile_workflow(
        {
            "schema_version": "1.0",
            "id": "wf_yt_music_test",
            "name": "Open YouTube Music",
            "version": "1.0.0",
            "description": "Browser-only workflow with zero local folder roles.",
            "language": "en",
            "roles": {},
            "allowed_domains": ["music.youtube.com"],
            "steps": [
                {
                    "id": "goto_1",
                    "type": "browser_goto",
                    "params": {"url": "https://music.youtube.com/"},
                    "inputs": [],
                    "outputs": [],
                }
            ],
        },
        is_model_draft=True,
    )


def test_browser_only_workflow_dry_run_needs_no_allowed_folders(tmp_path: Path) -> None:
    paths = WorkletPaths.from_root(tmp_path / "data").ensure_dirs()
    db = WorkletDB(paths.db_path)
    manager = RunManager(paths, db)

    async def _run() -> str:
        rec = await manager.start_run(
            _sample_browser_only_workflow(),
            allowed_roots=[],
            role_bindings={},
            dry_run=True,
        )
        final = await manager.wait_for_run(rec.run_id)
        return final.status

    assert asyncio.run(_run()) == "completed"


def test_browser_only_workflow_live_run_uses_engine_or_reports_missing_playwright(
    tmp_path: Path, monkeypatch
) -> None:
    import worklet.runner as runner_mod
    from worklet.browser_backend import FakeBrowserBackend
    from worklet.browser_models import PageSnapshot

    class StubBackend(FakeBrowserBackend):
        def __init__(self, browser_choice: str = "auto") -> None:
            super().__init__()
            self.browser_choice = browser_choice

        def goto(self, url: str) -> PageSnapshot:
            return PageSnapshot(url=url, title="YouTube Music", visible_text="Liked Music")

    monkeypatch.setattr(runner_mod, "PlaywrightBrowserBackend", StubBackend)

    paths = WorkletPaths.from_root(tmp_path / "data").ensure_dirs()
    db = WorkletDB(paths.db_path)
    manager = RunManager(paths, db)

    async def _run() -> tuple[str, dict]:
        rec = await manager.start_run(
            _sample_browser_only_workflow(),
            allowed_roots=[],
            role_bindings={},
            dry_run=False,
        )
        final = await manager.wait_for_run(rec.run_id)
        return final.status, final.outputs

    status, outputs = asyncio.run(_run())
    assert status == "completed"
    assert outputs["goto_1"]["url"] == "https://music.youtube.com/"


def test_browser_waiting_user_pause_and_resume_keeps_session_alive(
    tmp_path: Path, monkeypatch
) -> None:
    import worklet.runner as runner_mod
    from worklet.browser_backend import FakeBrowserBackend
    from worklet.browser_models import PageSnapshot

    closed_count = {"n": 0}
    state = {"signed_in": False, "open": False}

    class LoginThenOkBackend(FakeBrowserBackend):
        def __init__(self, browser_choice: str = "auto") -> None:
            super().__init__()
            self.browser_choice = browser_choice

        def launch(self, **kwargs) -> None:
            state["open"] = True
            super().launch(**kwargs)

        def goto(self, url: str) -> PageSnapshot:
            if not state["signed_in"]:
                return PageSnapshot(url=url, title="Sign in", visible_text="Sign in to continue", has_password_input=True)
            return PageSnapshot(url=url, title="YouTube Music", visible_text="Library Liked Music")

        def snapshot(self) -> PageSnapshot:
            if not state["signed_in"]:
                return PageSnapshot(url="https://music.youtube.com/", title="Sign in", visible_text="Sign in", has_password_input=True)
            return PageSnapshot(url="https://music.youtube.com/", title="YouTube Music", visible_text="Library Liked Music")

        def close(self) -> None:
            closed_count["n"] += 1
            state["open"] = False
            super().close()

    monkeypatch.setattr(runner_mod, "PlaywrightBrowserBackend", LoginThenOkBackend)
    paths = WorkletPaths.from_root(tmp_path / "data").ensure_dirs()
    db = WorkletDB(paths.db_path)
    manager = RunManager(paths, db)

    async def _run() -> str:
        rec = await manager.start_run(
            _sample_browser_only_workflow(),
            allowed_roots=[],
            role_bindings={},
            dry_run=False,
        )
        for _ in range(50):
            if rec.status == "waiting_user":
                break
            await asyncio.sleep(0.05)
        assert rec.status == "waiting_user"
        assert closed_count["n"] == 1  # Switched HEADLESS -> HEADED once.
        assert state["open"] is True  # Headed browser stays open while waiting!
        state["signed_in"] = True
        assert manager.resume_run(rec.run_id, continue_run=True) is True
        final = await manager.wait_for_run(rec.run_id)
        return final.status

    assert asyncio.run(_run()) == "completed"
    assert state["open"] is False
    assert closed_count["n"] >= 2


