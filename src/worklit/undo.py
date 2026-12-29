"""Reverse-order, non-overwriting undo engine backed by a RunJournal."""

from __future__ import annotations

import shutil
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .fs_ops import sha256_file
from .journal import RunJournal
from .models import SandboxError
from .sandbox import PathSandbox

WEB_UNDO_EN = "Web submissions and external uploads cannot be undone automatically. Check the portal directly."
WEB_UNDO_HI = "वेब सबमिशन और अपलोड अपने-आप वापस नहीं लिए जा सकते। कृपया सीधे पोर्टल पर जांचें।"


@dataclass
class UndoSummary:
    restored: list[str] = field(default_factory=list)
    trashed_created: list[str] = field(default_factory=list)
    skipped_conflicts: list[str] = field(default_factory=list)
    irreversible_notices: list[str] = field(default_factory=list)


def _trash_created_file(path: Path, trash_dir: Path) -> Path:
    trash_dir.mkdir(parents=True, exist_ok=True)
    dest = trash_dir / f"undo_{uuid.uuid4().hex}_{path.name}"
    shutil.move(str(path), str(dest))
    return dest


def _already_undone_seqs(entries: list[dict[str, Any]]) -> set[int]:
    done: set[int] = set()
    for entry in entries:
        if entry.get("phase") == "undo" and entry.get("status") == "undone":
            seq = entry.get("meta", {}).get("undoes_seq")
            if isinstance(seq, int):
                done.add(seq)
    return done


def undo_run(
    journal: RunJournal,
    sandbox: PathSandbox,
    trash_dir: Path,
) -> UndoSummary:
    """Undo reversible file operations from a run journal in reverse order.

    Guarantees:
    - Never overwrites an existing file during restoration.
    - Moves created artifacts (copies, zips, reports) to Kitbag trash instead of hard deleting,
      and refuses if the file hash changed since the run created it.
    - Clearly reports web actions as irreversible.
    - Safe to invoke twice (already-undone ops are skipped).
    """
    entries = journal.read_entries()
    already_done = _already_undone_seqs(entries)
    summary = UndoSummary()
    trash_root = Path(trash_dir).resolve()

    candidates = [
        entry
        for entry in entries
        if entry.get("phase") == "after"
        and entry.get("status") == "ok"
        and isinstance(entry.get("undo_op"), dict)
        and entry["seq"] not in already_done
    ]

    for entry in reversed(candidates):
        seq = entry["seq"]
        op = entry["undo_op"]
        kind = op["kind"]
        step_id = entry.get("step_id")
        step_type = entry.get("step_type")

        if kind == "none":
            continue

        if kind == "web_action" or op.get("irreversible"):
            summary.irreversible_notices.append(WEB_UNDO_EN)
            journal.record(
                phase="undo",
                action="undo_web_action_notice",
                status="skipped",
                reason="Web submission cannot be undone.",
                message_en=WEB_UNDO_EN,
                message_hi=WEB_UNDO_HI,
                step_id=step_id,
                step_type=step_type,
                paths=list(entry.get("paths", [])),
                meta={"undoes_seq": seq, "irreversible": True},
            )
            continue

        if kind == "moved":
            _undo_moved(entry, op, sandbox, journal, summary)
        elif kind in {"copy_created", "zip_created", "report_created"}:
            _undo_created_artifact(entry, op, sandbox, trash_root, journal, summary)
        elif kind == "trashed":
            _undo_trashed(entry, op, sandbox, trash_root, journal, summary)

    return summary


def _undo_moved(
    entry: dict[str, Any],
    op: dict[str, Any],
    sandbox: PathSandbox,
    journal: RunJournal,
    summary: UndoSummary,
) -> None:
    seq = entry["seq"]
    src_raw, dst_raw = op.get("src"), op.get("dst")
    if not src_raw or not dst_raw:
        return
    try:
        src = sandbox.assert_allowed(Path(src_raw))
        dst = sandbox.assert_allowed(Path(dst_raw))
    except SandboxError as exc:
        summary.skipped_conflicts.append(str(exc))
        journal.record(
            phase="undo",
            action="undo_move_blocked",
            status="conflict",
            reason=str(exc),
            message_en=f"Undo skipped because path is outside allowed folders.",
            message_hi="Undo छोड़ दिया गया क्योंकि पथ अनुमत फ़ोल्डरों से बाहर है।",
            step_id=entry.get("step_id"),
            step_type=entry.get("step_type"),
            meta={"undoes_seq": seq},
        )
        return

    if src.exists():
        summary.skipped_conflicts.append(str(src))
        journal.record(
            phase="undo",
            action="undo_move_conflict",
            status="conflict",
            reason="Original path already exists; refusing to overwrite.",
            message_en=f"Skipped restoring '{src.name}' because a file already exists there.",
            message_hi=f"'{src.name}' को वापस नहीं रखा गया क्योंकि वहाँ पहले से एक फ़ाइल मौजूद है।",
            step_id=entry.get("step_id"),
            step_type=entry.get("step_type"),
            paths=[str(src), str(dst)],
            meta={"undoes_seq": seq},
        )
        return
    if not dst.is_file():
        summary.skipped_conflicts.append(str(dst))
        journal.record(
            phase="undo",
            action="undo_move_missing",
            status="conflict",
            reason="Moved file no longer exists.",
            message_en=f"Skipped restoring '{src.name}' because '{dst.name}' is missing.",
            message_hi=f"'{src.name}' को वापस नहीं रखा गया क्योंकि '{dst.name}' अब मौजूद नहीं है।",
            step_id=entry.get("step_id"),
            step_type=entry.get("step_type"),
            paths=[str(src), str(dst)],
            meta={"undoes_seq": seq},
        )
        return

    src.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(dst), str(src))
    summary.restored.append(str(src))
    journal.record(
        phase="undo",
        action="undo_move",
        status="undone",
        reason="Restored moved file to its original path.",
        message_en=f"Restored '{src.name}' back to its original location.",
        message_hi=f"'{src.name}' को उसके मूल स्थान पर वापस रख दिया गया।",
        step_id=entry.get("step_id"),
        step_type=entry.get("step_type"),
        paths=[str(dst), str(src)],
        meta={"undoes_seq": seq},
    )


def _undo_created_artifact(
    entry: dict[str, Any],
    op: dict[str, Any],
    sandbox: PathSandbox,
    trash_root: Path,
    journal: RunJournal,
    summary: UndoSummary,
) -> None:
    seq = entry["seq"]
    dst_raw = op.get("dst")
    if not dst_raw:
        return
    try:
        dst = sandbox.assert_allowed(Path(dst_raw))
    except SandboxError as exc:
        summary.skipped_conflicts.append(str(exc))
        journal.record(
            phase="undo",
            action="undo_artifact_blocked",
            status="conflict",
            reason=str(exc),
            message_en="Undo skipped because artifact path is outside allowed folders.",
            message_hi="Undo छोड़ दिया गया क्योंकि फ़ाइल का पथ अनुमत फ़ोल्डरों से बाहर है।",
            step_id=entry.get("step_id"),
            step_type=entry.get("step_type"),
            meta={"undoes_seq": seq},
        )
        return

    if not dst.is_file():
        summary.skipped_conflicts.append(str(dst))
        journal.record(
            phase="undo",
            action="undo_artifact_missing",
            status="conflict",
            reason="Created file is already missing.",
            message_en=f"Skipped undoing '{dst.name}' because it no longer exists.",
            message_hi=f"'{dst.name}' का Undo छोड़ दिया गया क्योंकि यह अब मौजूद नहीं है।",
            step_id=entry.get("step_id"),
            step_type=entry.get("step_type"),
            paths=[str(dst)],
            meta={"undoes_seq": seq},
        )
        return

    expected_hash = op.get("sha256_after")
    if expected_hash and sha256_file(dst) != expected_hash:
        summary.skipped_conflicts.append(str(dst))
        journal.record(
            phase="undo",
            action="undo_artifact_modified",
            status="conflict",
            reason="File was modified after run; refusing to remove.",
            message_en=f"Skipped removing '{dst.name}' because it changed after the run.",
            message_hi=f"'{dst.name}' को नहीं हटाया गया क्योंकि रन के बाद इसमें बदलाव हुआ है।",
            step_id=entry.get("step_id"),
            step_type=entry.get("step_type"),
            paths=[str(dst)],
            meta={"undoes_seq": seq},
        )
        return

    trashed_to = _trash_created_file(dst, trash_root)
    summary.trashed_created.append(str(dst))
    journal.record(
        phase="undo",
        action="undo_created_artifact",
        status="undone",
        reason="Moved created artifact to Kitbag trash.",
        message_en=f"Removed created file '{dst.name}' by moving it to Kitbag trash.",
        message_hi=f"बनाई गई फ़ाइल '{dst.name}' को Kitbag ट्रैश में भेजकर हटाया गया।",
        step_id=entry.get("step_id"),
        step_type=entry.get("step_type"),
        paths=[str(dst), str(trashed_to)],
        meta={"undoes_seq": seq},
    )


def _undo_trashed(
    entry: dict[str, Any],
    op: dict[str, Any],
    sandbox: PathSandbox,
    trash_root: Path,
    journal: RunJournal,
    summary: UndoSummary,
) -> None:
    seq = entry["seq"]
    src_raw, trash_raw = op.get("src"), op.get("trash_path")
    if not src_raw or not trash_raw:
        return
    try:
        src = sandbox.assert_allowed(Path(src_raw))
        trash_sandbox = PathSandbox([trash_root])
        trash_path = trash_sandbox.assert_allowed(Path(trash_raw))
    except SandboxError as exc:
        summary.skipped_conflicts.append(str(exc))
        journal.record(
            phase="undo",
            action="undo_trash_blocked",
            status="conflict",
            reason=str(exc),
            message_en="Undo skipped because restore path or trash path failed sandbox check.",
            message_hi="Undo छोड़ दिया गया क्योंकि फ़ाइल या ट्रैश का पथ सुरक्षित सीमा से बाहर है।",
            step_id=entry.get("step_id"),
            step_type=entry.get("step_type"),
            meta={"undoes_seq": seq},
        )
        return

    if src.exists():
        summary.skipped_conflicts.append(str(src))
        journal.record(
            phase="undo",
            action="undo_trash_conflict",
            status="conflict",
            reason="Original path already exists; refusing to overwrite.",
            message_en=f"Skipped restoring '{src.name}' from trash because a file already exists there.",
            message_hi=f"'{src.name}' को ट्रैश से वापस नहीं रखा गया क्योंकि वहाँ पहले से एक फ़ाइल मौजूद है।",
            step_id=entry.get("step_id"),
            step_type=entry.get("step_type"),
            paths=[str(trash_path), str(src)],
            meta={"undoes_seq": seq},
        )
        return
    if not trash_path.is_file():
        summary.skipped_conflicts.append(str(trash_path))
        journal.record(
            phase="undo",
            action="undo_trash_missing",
            status="conflict",
            reason="Trash copy is missing (possibly emptied).",
            message_en=f"Could not restore '{src.name}' because the trash copy is missing.",
            message_hi=f"'{src.name}' को वापस नहीं लाया जा सका क्योंकि ट्रैश में इसकी प्रति नहीं मिली।",
            step_id=entry.get("step_id"),
            step_type=entry.get("step_type"),
            paths=[str(trash_path), str(src)],
            meta={"undoes_seq": seq},
        )
        return

    src.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(trash_path), str(src))
    summary.restored.append(str(src))
    journal.record(
        phase="undo",
        action="undo_trash",
        status="undone",
        reason="Restored file from Kitbag trash.",
        message_en=f"Restored '{src.name}' from Kitbag trash.",
        message_hi=f"'{src.name}' को Kitbag ट्रैश से वापस लाया गया।",
        step_id=entry.get("step_id"),
        step_type=entry.get("step_type"),
        paths=[str(trash_path), str(src)],
        meta={"undoes_seq": seq},
    )
