"""Shared pytest fixtures using isolated temporary folders (never touches %LOCALAPPDATA%)."""

from __future__ import annotations

from pathlib import Path

import pytest

from worklit.config import WorklitPaths
from worklit.journal import RunJournal
from worklit.sandbox import PathSandbox


@pytest.fixture
def kitbag_paths(tmp_path: Path) -> WorklitPaths:
    return WorklitPaths.from_root(tmp_path / "kitbag_data").ensure_dirs()


@pytest.fixture
def allowed_workspace(tmp_path: Path) -> dict[str, Path]:
    allowed = tmp_path / "allowed"
    lab = allowed / "lab_folder"
    output = allowed / "output"
    outside = tmp_path / "outside"
    lab.mkdir(parents=True)
    output.mkdir(parents=True)
    outside.mkdir(parents=True)
    return {"allowed": allowed, "lab": lab, "output": output, "outside": outside}


@pytest.fixture
def sandbox(allowed_workspace: dict[str, Path]) -> PathSandbox:
    return PathSandbox(
        allowed_roots=[allowed_workspace["allowed"]],
        role_bindings={
            "lab_folder": allowed_workspace["lab"],
            "output_folder": allowed_workspace["output"],
        },
    )


@pytest.fixture
def journal(kitbag_paths: WorklitPaths) -> RunJournal:
    return RunJournal(
        log_path=kitbag_paths.logs / "run-001.jsonl",
        run_id="run-001",
        workflow_id="wf-test",
    )
