"""Portability & safety verification tests for every sample .worklet file in sample_workflows/."""

from __future__ import annotations

import asyncio
import json
import re
import zipfile
from pathlib import Path

import pytest

from worklet.config import WorkletPaths
from worklet.db import WorkletDB
from worklet.packager import commit_import_kitbag, stage_import_kitbag
from worklet.runner import RunManager
from worklet.security import contains_secret

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "sample_workflows"
HARDCODED_PATH_RE = re.compile(r"([A-Za-z]:\\|\\\\[A-Za-z0-9._-]+\\|/Users/|/home/)")


def _sample_files() -> list[Path]:
    return sorted(SAMPLES_DIR.glob("*.worklet"))


def test_five_sample_worklet_files_exist() -> None:
    files = _sample_files()
    assert {p.name for p in files} == {
        "downloads_weekly_cleanup.worklet",
        "notes_to_flashcards.worklet",
        "organizer_to_submission.worklet",
        "study_folder_organizer.worklet",
        "submission_assistant.worklet",
    }


@pytest.mark.parametrize("pkg_path", _sample_files(), ids=lambda p: p.name)
def test_sample_worklet_is_portable_secret_free_and_imports_on_clean_pc(
    pkg_path: Path,
    tmp_path: Path,
) -> None:
    # 1. Inspect raw archive entries for portability & secrets.
    with zipfile.ZipFile(pkg_path, "r") as zf:
        names = set(zf.namelist())
        assert {"manifest.json", "workflow.json", "checksums.json"} <= names
        for name in names:
            lower = name.lower()
            assert "cookie" not in lower
            assert ".env" not in lower
            assert "profile" not in lower
            data = zf.read(name).decode("utf-8", errors="ignore")
            assert not contains_secret(data), f"Secret-like pattern found in {pkg_path.name}:{name}"
            if name in {"manifest.json", "workflow.json"}:
                assert not HARDCODED_PATH_RE.search(data), f"Hardcoded path found in {pkg_path.name}:{name}"
                parsed = json.loads(data)
                assert parsed["schema_version"] == "1.0"

    # 2. Stage & commit into a totally fresh simulated second PC profile with different user folders!
    fresh_paths = WorkletPaths.from_root(tmp_path / "other_pc_appdata" / "Kitbag").ensure_dirs()
    fresh_db = WorkletDB(fresh_paths.db_path)

    staged = stage_import_kitbag(pkg_path, fresh_paths)
    role_root = tmp_path / "other_user_profile_folders"
    role_root.mkdir(parents=True)
    bindings: dict[str, str] = {}
    for role in staged.workflow["roles"]:
        d = role_root / f"custom_{role}"
        d.mkdir(parents=True)
        bindings[role] = str(d)

    installed = commit_import_kitbag(
        staged.stage_id,
        fresh_paths,
        fresh_db,
        accepted=True,
        role_bindings=bindings,
    )
    assert installed["metadata"]["source"] == "imported"
    assert fresh_db.get_setting(f"role_bindings:{installed['id']}") == bindings


def test_downloads_weekly_cleanup_dry_run_on_clean_pc(tmp_path: Path) -> None:
    pkg_path = SAMPLES_DIR / "downloads_weekly_cleanup.worklet"
    fresh_paths = WorkletPaths.from_root(tmp_path / "pc2").ensure_dirs()
    fresh_db = WorkletDB(fresh_paths.db_path)
    staged = stage_import_kitbag(pkg_path, fresh_paths)

    allowed = tmp_path / "pc2_allowed"
    downloads = allowed / "MyDownloads"
    output = allowed / "MyOutput"
    downloads.mkdir(parents=True)
    output.mkdir(parents=True)
    sample_file = downloads / "lecture_slides.txt"
    sample_file.write_text("synthetic download", encoding="utf-8")

    wf = commit_import_kitbag(
        staged.stage_id,
        fresh_paths,
        fresh_db,
        accepted=True,
        role_bindings={"downloads": str(downloads), "output_folder": str(output)},
    )
    manager = RunManager(fresh_paths, fresh_db)

    async def _dry_run() -> str:
        rec = await manager.start_run(
            wf,
            allowed_roots=[allowed],
            role_bindings={"downloads": str(downloads), "output_folder": str(output)},
            dry_run=True,
        )
        final = await manager.wait_for_run(rec.run_id)
        return final.status

    assert asyncio.run(_dry_run()) == "completed"
    assert sample_file.exists()
    assert list(output.iterdir()) == []
