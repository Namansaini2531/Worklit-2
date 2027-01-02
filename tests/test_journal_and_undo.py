"""Tests for write-ahead JSONL journal, secret redaction, dry run, undo, and Hindi logs."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from worklet.config import WorkletPaths
from worklet.fs_ops import SandboxedFileOps, sha256_file
from worklet.journal import RunJournal, format_log_lines
from worklet.models import SandboxError, SensitiveFileError
from worklet.sandbox import PathSandbox
from worklet.undo import WEB_UNDO_EN, undo_run


def test_dry_run_changes_nothing(
    sandbox: PathSandbox,
    journal: RunJournal,
    kitbag_paths: WorkletPaths,
    allowed_workspace: dict[str, Path],
) -> None:
    src = allowed_workspace["lab"] / "draft.txt"
    src.write_text("synthetic lab draft", encoding="utf-8")
    original_hash = sha256_file(src)

    ops = SandboxedFileOps(sandbox, journal, kitbag_paths.trash, dry_run=True)
    copy_dst = allowed_workspace["output"] / "LAB1_draft.txt"
    move_dst = allowed_workspace["output"] / "moved.txt"
    zip_dst = allowed_workspace["output"] / "bundle.zip"
    report_dst = allowed_workspace["output"] / "report.md"

    ops.rename_copy(src, copy_dst, step_id="s1")
    ops.move_file(src, move_dst, step_id="s2")
    ops.trash_file(src, step_id="s3")
    ops.zip_files([(src, "draft.txt")], zip_dst, step_id="s4")
    ops.write_report(report_dst, "report body", step_id="s5")

    assert src.exists()
    assert sha256_file(src) == original_hash
    assert not copy_dst.exists()
    assert not move_dst.exists()
    assert not zip_dst.exists()
    assert not report_dst.exists()
    assert list(kitbag_paths.trash.iterdir()) == []
    assert all(e["phase"] == "skipped" for e in journal.read_entries())


def test_apply_then_undo_restores_names_and_hashes(
    sandbox: PathSandbox,
    journal: RunJournal,
    kitbag_paths: WorkletPaths,
    allowed_workspace: dict[str, Path],
) -> None:
    f_copy = allowed_workspace["lab"] / "report.txt"
    f_move = allowed_workspace["lab"] / "notes.txt"
    f_trash = allowed_workspace["lab"] / "obsolete.txt"
    f_copy.write_text("alpha synthetic report", encoding="utf-8")
    f_move.write_text("beta synthetic notes", encoding="utf-8")
    f_trash.write_text("gamma obsolete synthetic", encoding="utf-8")

    before_hashes = {
        "copy": sha256_file(f_copy),
        "move": sha256_file(f_move),
        "trash": sha256_file(f_trash),
    }

    ops = SandboxedFileOps(sandbox, journal, kitbag_paths.trash, dry_run=False)
    copied = ops.rename_copy(f_copy, allowed_workspace["output"] / "ROLL101_report.txt", step_id="copy1")
    moved = ops.move_file(f_move, allowed_workspace["output"] / "organized_notes.txt", step_id="move1")
    zipped = ops.zip_files([(copied, copied.name)], allowed_workspace["output"] / "lab1.zip", step_id="zip1")
    report = ops.write_report(allowed_workspace["output"] / "summary.md", "# Summary\nSynthetic", step_id="rep1")
    trashed = ops.trash_file(f_trash, step_id="del1")

    assert copied.exists() and moved.exists() and zipped.exists() and report.exists() and trashed.exists()
    assert not f_move.exists() and not f_trash.exists()

    # Record a simulated web submission to confirm undo explicitly states it cannot be undone.
    journal.record(
        phase="after",
        action="browser_submit",
        status="ok",
        reason="Submitted mock assignment.",
        message_en="Submitted lab1.zip on the local portal.",
        message_hi="स्थानीय पोर्टल पर lab1.zip जमा किया गया।",
        step_id="submit1",
        step_type="browser_click",
        undo_op={"kind": "web_action", "irreversible": True},
    )

    summary = undo_run(journal, sandbox, kitbag_paths.trash)
    assert str(f_move.resolve()) in summary.restored
    assert str(f_trash.resolve()) in summary.restored
    assert len(summary.trashed_created) == 3
    assert WEB_UNDO_EN in summary.irreversible_notices

    # Original files restored with exact hashes; created artifacts removed from output folder.
    assert f_copy.exists() and sha256_file(f_copy) == before_hashes["copy"]
    assert f_move.exists() and sha256_file(f_move) == before_hashes["move"]
    assert f_trash.exists() and sha256_file(f_trash) == before_hashes["trash"]
    assert not copied.exists()
    assert not moved.exists()
    assert not zipped.exists()
    assert not report.exists()

    # Second undo is idempotent for already-undone file ops.
    summary_2 = undo_run(journal, sandbox, kitbag_paths.trash)
    assert summary_2.restored == []
    assert summary_2.trashed_created == []


def test_undo_never_overwrites_existing_file(
    sandbox: PathSandbox,
    journal: RunJournal,
    kitbag_paths: WorkletPaths,
    allowed_workspace: dict[str, Path],
) -> None:
    src = allowed_workspace["lab"] / "item.txt"
    src.write_text("original", encoding="utf-8")
    ops = SandboxedFileOps(sandbox, journal, kitbag_paths.trash)
    dst = ops.move_file(src, allowed_workspace["output"] / "item.txt", step_id="m1")

    # User creates a new file at original location before running undo.
    src.write_text("new user content", encoding="utf-8")
    summary = undo_run(journal, sandbox, kitbag_paths.trash)
    assert len(summary.skipped_conflicts) == 1
    assert src.read_text(encoding="utf-8") == "new user content"
    assert dst.exists()


def test_undo_refuses_to_remove_modified_created_file(
    sandbox: PathSandbox,
    journal: RunJournal,
    kitbag_paths: WorkletPaths,
    allowed_workspace: dict[str, Path],
) -> None:
    report = allowed_workspace["output"] / "notes.md"
    ops = SandboxedFileOps(sandbox, journal, kitbag_paths.trash)
    ops.write_report(report, "initial synthetic", step_id="r1")
    report.write_text("user edited later", encoding="utf-8")

    summary = undo_run(journal, sandbox, kitbag_paths.trash)
    assert len(summary.skipped_conflicts) == 1
    assert report.read_text(encoding="utf-8") == "user edited later"


def test_sensitive_file_blocked_and_logged(
    sandbox: PathSandbox,
    journal: RunJournal,
    kitbag_paths: WorkletPaths,
    allowed_workspace: dict[str, Path],
) -> None:
    env_file = allowed_workspace["lab"] / ".env"
    env_file.write_text("FAKE_SECRET=synthetic", encoding="utf-8")
    ops = SandboxedFileOps(sandbox, journal, kitbag_paths.trash)
    with pytest.raises(SensitiveFileError):
        ops.rename_copy(env_file, allowed_workspace["output"] / "env_copy.txt", step_id="s_env")

    entries = journal.read_entries()
    assert entries[-1]["phase"] == "blocked"
    assert entries[-1]["status"] == "blocked"


def test_no_secrets_or_file_contents_in_journal_and_hindi_readable(journal: RunJournal) -> None:
    fake_api_key = "sk-" + "A1b2C3d4E5f6G7h8I9j0"
    fake_gemini = "AIza" + "SyFakeTestKey1234567890abcdef"
    journal.record(
        phase="info",
        action="test_redact",
        status="ok",
        reason=f"Saw key {fake_api_key} and password=supersecret",
        message_en=f"Checked note with token {fake_gemini}.",
        message_hi="फ़ाइल की जाँच पूरी हुई; कोई गुप्त मान सहेजा नहीं गया।",
        meta={
            "content": "PRIVATE FILE BODY MUST DROP",
            "api_key": fake_api_key,
            "password": "secret-value",
            "count": 3,
        },
    )

    raw_text = journal.log_path.read_text(encoding="utf-8")
    assert fake_api_key not in raw_text
    assert fake_gemini not in raw_text
    assert "supersecret" not in raw_text
    assert "PRIVATE FILE BODY MUST DROP" not in raw_text

    parsed = json.loads(raw_text.strip())
    assert parsed["meta"] == {"count": 3}

    hi_lines = format_log_lines(journal.read_entries(), language="hi")
    assert "फ़ाइल की जाँच पूरी हुई" in hi_lines[0]
    en_lines = format_log_lines(journal.read_entries(), language="en")
    assert "[REDACTED]" in en_lines[0]


def test_write_report_refuses_overwrite(
    sandbox: PathSandbox,
    journal: RunJournal,
    kitbag_paths: WorkletPaths,
    allowed_workspace: dict[str, Path],
) -> None:
    target = allowed_workspace["output"] / "exists.md"
    target.write_text("keep me", encoding="utf-8")
    ops = SandboxedFileOps(sandbox, journal, kitbag_paths.trash)
    with pytest.raises(SandboxError):
        ops.write_report(target, "overwrite attempt")
    assert target.read_text(encoding="utf-8") == "keep me"
