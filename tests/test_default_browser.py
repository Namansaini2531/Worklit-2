"""Tests for default browser detection, resolution, and settings persistence."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from worklet.context import resolve_browser_launch_spec
from worklet.credentials import CredentialStore, InMemoryCredentialBackend
from worklet.server import create_app


def test_resolve_browser_launch_spec_auto_and_explicit(monkeypatch) -> None:
    import worklet.context as ctx

    monkeypatch.setattr(
        ctx,
        "detect_installed_browsers",
        lambda: [
            {"id": "msedge", "name": "Microsoft Edge", "path": r"C:\Edge\msedge.exe", "playwright_supported": True},
            {"id": "brave", "name": "Brave", "path": r"C:\Brave\brave.exe", "playwright_supported": True},
        ],
    )
    monkeypatch.setattr(ctx, "_detect_windows_default_browser_id", lambda: "brave")

    bid, name, kwargs = resolve_browser_launch_spec("auto")
    assert bid == "brave"
    assert name == "Brave"
    assert kwargs == {"executable_path": r"C:\Brave\brave.exe"}

    bid2, _name2, kwargs2 = resolve_browser_launch_spec("msedge")
    assert bid2 == "msedge"
    assert kwargs2 == {"channel": "msedge"}

    bid3, _name3, kwargs3 = resolve_browser_launch_spec("chrome")
    assert bid3 == "chrome"
    assert kwargs3 == {}


def test_api_default_browser_setting(tmp_path: Path) -> None:
    app = create_app(
        data_dir=str(tmp_path / "app"),
        launch_token="tok-browser",
        credentials=CredentialStore(backend=InMemoryCredentialBackend()),
    )
    client = TestClient(app)
    headers = {"X-Worklet-Token": "tok-browser"}

    res = client.post("/api/settings", headers=headers, json={"default_browser": "chrome"})
    assert res.status_code == 200
    assert res.json()["default_browser"] == "chrome"

    bad = client.post("/api/settings", headers=headers, json={"default_browser": "netscape"})
    assert bad.status_code == 422
