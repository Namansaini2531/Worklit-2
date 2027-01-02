"""Append-only, fsynced JSON-lines audit journal with English and Hindi messages."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import SCHEMA_VERSION
from .models import JournalError
from .schemas import validate_against_schema
from .security import redact_text, sanitize_meta


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class RunJournal:
    """Writes validated JSONL entries for a single workflow run.

    Rules enforced here:
    - Each mutation logs a 'before' entry flushed + fsynced prior to touching disk.
    - Never logs file contents, passwords, cookies, or API keys.
    - Every entry carries plain-language English and Hindi messages.
    """

    def __init__(self, log_path: Path, run_id: str, workflow_id: str) -> None:
        self.log_path = Path(log_path)
        self.run_id = run_id
        self.workflow_id = workflow_id
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._seq = self._compute_next_seq()

    def _compute_next_seq(self) -> int:
        if not self.log_path.exists():
            return 1
        last_seq = 0
        for line in self.log_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
                last_seq = max(last_seq, int(entry.get("seq", 0)))
            except (ValueError, TypeError):
                raise JournalError(f"Corrupted journal line in {self.log_path}")
        return last_seq + 1

    def record(
        self,
        *,
        phase: str,
        action: str,
        status: str,
        reason: str,
        message_en: str,
        message_hi: str,
        step_id: str | None = None,
        step_type: str | None = None,
        paths: list[str] | None = None,
        undo_op: dict[str, Any] | None = None,
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Append one validated, redacted journal entry with flush + fsync."""
        sanitized_paths = [redact_text(str(p))[:512] for p in (paths or [])][:64]
        sanitized_undo = _sanitize_undo_op(undo_op)
        entry: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "seq": self._seq,
            "timestamp": utc_now_iso(),
            "run_id": self.run_id,
            "workflow_id": self.workflow_id,
            "step_id": step_id,
            "step_type": step_type,
            "phase": phase,
            "action": action,
            "status": status,
            "reason": redact_text(reason)[:500],
            "message_en": redact_text(message_en)[:600],
            "message_hi": redact_text(message_hi)[:600],
            "paths": sanitized_paths,
            "undo_op": sanitized_undo,
            "meta": sanitize_meta(meta),
        }
        validate_against_schema("journal_entry", entry)

        serialized = json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n"
        with self.log_path.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(serialized)
            fh.flush()
            os.fsync(fh.fileno())
        self._seq += 1
        return entry

    def read_entries(self) -> list[dict[str, Any]]:
        """Read and return all entries from this journal in sequence order."""
        return read_journal_file(self.log_path)


def _sanitize_undo_op(undo_op: dict[str, Any] | None) -> dict[str, Any] | None:
    if undo_op is None:
        return None
    clean = dict(undo_op)
    for key in ("src", "dst", "trash_path", "note_en", "note_hi"):
        if key in clean and isinstance(clean[key], str):
            clean[key] = redact_text(clean[key])
    return clean


def read_journal_file(path: Path) -> list[dict[str, Any]]:
    """Load all entries from a JSONL journal file."""
    if not path.exists():
        return []
    entries: list[dict[str, Any]] = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError as exc:
            raise JournalError(f"Invalid JSON in journal {path} at line {lineno}: {exc}") from exc
        entries.append(entry)
    return entries


def format_log_lines(entries: list[dict[str, Any]], language: str = "en") -> list[str]:
    """Render readable plain-language lines in English ('en'), Hindi ('hi'), or Marathi ('mr')."""
    lines: list[str] = []
    for entry in entries:
        status = entry["status"].upper()
        phase = entry["phase"]
        if language == "mr":
            msg = entry.get("message_mr") or entry.get("message_hi") or entry["message_en"]
        elif language == "hi":
            msg = entry["message_hi"]
        else:
            msg = entry["message_en"]
        lines.append(f"[#{entry['seq']:03d} | {phase}/{status}] {msg}")
    return lines
