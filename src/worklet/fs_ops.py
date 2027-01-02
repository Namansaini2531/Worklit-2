"""Minimal sandboxed, journaled, non-overwriting file operations used by Worklet & tests."""

from __future__ import annotations

import hashlib
import shutil
import uuid
import zipfile
from pathlib import Path

from .journal import RunJournal
from .models import SandboxError, SensitiveFileError
from .sandbox import PathSandbox, validate_safe_relative_path
from .security import is_sensitive_filename


def sha256_file(path: Path) -> str:
    """Compute hex SHA-256 digest of a file using bounded chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(65536):
            digest.update(chunk)
    return digest.hexdigest()


class SandboxedFileOps:
    """Performs reversible file mutations with write-ahead journaling and dry-run support."""

    def __init__(
        self,
        sandbox: PathSandbox,
        journal: RunJournal,
        trash_dir: Path,
        *,
        dry_run: bool = False,
    ) -> None:
        self.sandbox = sandbox
        self.journal = journal
        self.trash_dir = Path(trash_dir).resolve()
        self.trash_dir.mkdir(parents=True, exist_ok=True)
        self.dry_run = dry_run

    def _guard_sensitive(self, path: Path, step_id: str | None, step_type: str, approved_sensitive: bool) -> None:
        if is_sensitive_filename(path) and not approved_sensitive:
            self.journal.record(
                phase="blocked",
                action=f"{step_type}_sensitive_blocked",
                status="blocked",
                reason="Sensitive file requires explicit approval.",
                message_en=f"Blocked access to sensitive file '{path.name}' because it was not approved.",
                message_hi=f"संवेदनशील फ़ाइल '{path.name}' तक पहुँच रोक दी गई क्योंकि इसकी अनुमति नहीं दी गई थी।",
                step_id=step_id,
                step_type=step_type,
                paths=[str(path)],
            )
            raise SensitiveFileError(f"Sensitive file blocked: {path.name}")

    def rename_copy(
        self,
        src: Path,
        dst: Path,
        *,
        step_id: str | None = None,
        approved_sensitive: bool = False,
    ) -> Path:
        """Copy src to dst without ever overwriting dst."""
        real_src = self.sandbox.assert_allowed(src)
        real_dst = self.sandbox.assert_allowed(dst)
        self._guard_sensitive(real_src, step_id, "rename_copy", approved_sensitive)
        if not real_src.is_file():
            raise SandboxError(f"Source file does not exist: {real_src}")
        if real_dst.exists():
            raise SandboxError(f"Destination already exists (refusing to overwrite): {real_dst}")

        src_hash = sha256_file(real_src)
        if self.dry_run:
            self.journal.record(
                phase="skipped",
                action="rename_copy_dry_run",
                status="skipped",
                reason="Dry run — no file written.",
                message_en=f"[Dry run] Would copy '{real_src.name}' to '{real_dst.name}'.",
                message_hi=f"[ड्राई रन] '{real_src.name}' की प्रति '{real_dst.name}' नाम से बनाई जाती।",
                step_id=step_id,
                step_type="rename_copy",
                paths=[str(real_src), str(real_dst)],
                meta={"dry_run": True, "sha256_src": src_hash},
            )
            return real_dst

        self.journal.record(
            phase="before",
            action="rename_copy",
            status="pending",
            reason="Preparing to create renamed copy.",
            message_en=f"Copying '{real_src.name}' to '{real_dst.name}'.",
            message_hi=f"'{real_src.name}' को '{real_dst.name}' के रूप में कॉपी किया जा रहा है।",
            step_id=step_id,
            step_type="rename_copy",
            paths=[str(real_src), str(real_dst)],
            undo_op={
                "kind": "copy_created",
                "irreversible": False,
                "src": str(real_src),
                "dst": str(real_dst),
                "sha256_before": src_hash,
            },
        )
        real_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(real_src, real_dst)
        dst_hash = sha256_file(real_dst)
        self.journal.record(
            phase="after",
            action="rename_copy",
            status="ok",
            reason="Renamed copy created safely.",
            message_en=f"Copied '{real_src.name}' to '{real_dst.name}' without changing the original.",
            message_hi=f"मूल फ़ाइल को बदले बिना '{real_src.name}' की प्रति '{real_dst.name}' बना दी गई।",
            step_id=step_id,
            step_type="rename_copy",
            paths=[str(real_src), str(real_dst)],
            undo_op={
                "kind": "copy_created",
                "irreversible": False,
                "src": str(real_src),
                "dst": str(real_dst),
                "sha256_before": src_hash,
                "sha256_after": dst_hash,
            },
        )
        return real_dst

    def move_file(
        self,
        src: Path,
        dst: Path,
        *,
        step_id: str | None = None,
        approved_sensitive: bool = False,
    ) -> Path:
        """Move src to dst inside sandbox without ever overwriting dst."""
        real_src = self.sandbox.assert_allowed(src)
        real_dst = self.sandbox.assert_allowed(dst)
        self._guard_sensitive(real_src, step_id, "move", approved_sensitive)
        if not real_src.is_file():
            raise SandboxError(f"Source file does not exist: {real_src}")
        if real_dst.exists():
            raise SandboxError(f"Destination already exists (refusing to overwrite): {real_dst}")

        src_hash = sha256_file(real_src)
        if self.dry_run:
            self.journal.record(
                phase="skipped",
                action="move_dry_run",
                status="skipped",
                reason="Dry run — no file moved.",
                message_en=f"[Dry run] Would move '{real_src.name}' to '{real_dst}'.",
                message_hi=f"[ड्राई रन] '{real_src.name}' को '{real_dst}' पर ले जाया जाता।",
                step_id=step_id,
                step_type="move",
                paths=[str(real_src), str(real_dst)],
                meta={"dry_run": True, "sha256_src": src_hash},
            )
            return real_dst

        self.journal.record(
            phase="before",
            action="move",
            status="pending",
            reason="Preparing to move file.",
            message_en=f"Moving '{real_src.name}' to '{real_dst}'.",
            message_hi=f"'{real_src.name}' को '{real_dst}' पर ले जाया जा रहा है।",
            step_id=step_id,
            step_type="move",
            paths=[str(real_src), str(real_dst)],
            undo_op={
                "kind": "moved",
                "irreversible": False,
                "src": str(real_src),
                "dst": str(real_dst),
                "sha256_before": src_hash,
            },
        )
        real_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(real_src), str(real_dst))
        dst_hash = sha256_file(real_dst)
        self.journal.record(
            phase="after",
            action="move",
            status="ok",
            reason="File moved successfully.",
            message_en=f"Moved '{real_src.name}' to '{real_dst}'.",
            message_hi=f"'{real_src.name}' को '{real_dst}' पर सफलतापूर्वक ले जाया गया।",
            step_id=step_id,
            step_type="move",
            paths=[str(real_src), str(real_dst)],
            undo_op={
                "kind": "moved",
                "irreversible": False,
                "src": str(real_src),
                "dst": str(real_dst),
                "sha256_before": src_hash,
                "sha256_after": dst_hash,
            },
        )
        return real_dst

    def trash_file(
        self,
        src: Path,
        *,
        step_id: str | None = None,
        approved_sensitive: bool = False,
    ) -> Path:
        """Soft-delete by moving src into the Kitbag trash folder."""
        real_src = self.sandbox.assert_allowed(src)
        self._guard_sensitive(real_src, step_id, "move", approved_sensitive)
        if not real_src.is_file():
            raise SandboxError(f"Source file does not exist: {real_src}")

        src_hash = sha256_file(real_src)
        trash_path = self.trash_dir / f"{uuid.uuid4().hex}_{real_src.name}"
        if self.dry_run:
            self.journal.record(
                phase="skipped",
                action="trash_dry_run",
                status="skipped",
                reason="Dry run — file not moved to trash.",
                message_en=f"[Dry run] Would move '{real_src.name}' to Kitbag trash.",
                message_hi=f"[ड्राई रन] '{real_src.name}' को Kitbag ट्रैश में भेजा जाता।",
                step_id=step_id,
                step_type="move",
                paths=[str(real_src)],
                meta={"dry_run": True},
            )
            return trash_path

        self.journal.record(
            phase="before",
            action="trash",
            status="pending",
            reason="Moving file to Kitbag trash (recoverable).",
            message_en=f"Moving '{real_src.name}' to Kitbag trash.",
            message_hi=f"'{real_src.name}' को Kitbag ट्रैश में भेजा जा रहा है।",
            step_id=step_id,
            step_type="move",
            paths=[str(real_src), str(trash_path)],
            undo_op={
                "kind": "trashed",
                "irreversible": False,
                "src": str(real_src),
                "trash_path": str(trash_path),
                "sha256_before": src_hash,
            },
        )
        shutil.move(str(real_src), str(trash_path))
        self.journal.record(
            phase="after",
            action="trash",
            status="ok",
            reason="File moved to Kitbag trash.",
            message_en=f"Moved '{real_src.name}' to Kitbag trash. Undo can restore it.",
            message_hi=f"'{real_src.name}' को Kitbag ट्रैश में भेज दिया गया। Undo से इसे वापस लाया जा सकता है।",
            step_id=step_id,
            step_type="move",
            paths=[str(real_src), str(trash_path)],
            undo_op={
                "kind": "trashed",
                "irreversible": False,
                "src": str(real_src),
                "trash_path": str(trash_path),
                "sha256_before": src_hash,
                "sha256_after": sha256_file(trash_path),
            },
        )
        return trash_path

    def write_report(
        self,
        dst: Path,
        content: str,
        *,
        step_id: str | None = None,
    ) -> Path:
        """Write a new report file without overwriting (never logs file content)."""
        real_dst = self.sandbox.assert_allowed(dst)
        if real_dst.exists():
            raise SandboxError(f"Report destination already exists (refusing to overwrite): {real_dst}")

        if self.dry_run:
            self.journal.record(
                phase="skipped",
                action="write_report_dry_run",
                status="skipped",
                reason="Dry run — no report written.",
                message_en=f"[Dry run] Would create report '{real_dst.name}'.",
                message_hi=f"[ड्राई रन] रिपोर्ट '{real_dst.name}' बनाई जाती।",
                step_id=step_id,
                step_type="write_report",
                paths=[str(real_dst)],
                meta={"dry_run": True, "size_bytes": len(content.encode("utf-8"))},
            )
            return real_dst

        self.journal.record(
            phase="before",
            action="write_report",
            status="pending",
            reason="Preparing to create report file.",
            message_en=f"Creating report '{real_dst.name}'.",
            message_hi=f"रिपोर्ट '{real_dst.name}' बनाई जा रही है।",
            step_id=step_id,
            step_type="write_report",
            paths=[str(real_dst)],
            undo_op={"kind": "report_created", "irreversible": False, "dst": str(real_dst)},
        )
        real_dst.parent.mkdir(parents=True, exist_ok=True)
        real_dst.write_text(content, encoding="utf-8")
        digest = sha256_file(real_dst)
        self.journal.record(
            phase="after",
            action="write_report",
            status="ok",
            reason="Report file created.",
            message_en=f"Created report '{real_dst.name}'.",
            message_hi=f"रिपोर्ट '{real_dst.name}' बना दी गई।",
            step_id=step_id,
            step_type="write_report",
            paths=[str(real_dst)],
            undo_op={
                "kind": "report_created",
                "irreversible": False,
                "dst": str(real_dst),
                "sha256_after": digest,
            },
            meta={"size_bytes": real_dst.stat().st_size},
        )
        return real_dst

    def zip_files(
        self,
        files: list[tuple[Path, str]],
        dst_zip: Path,
        *,
        step_id: str | None = None,
        approved_sensitive: bool = False,
    ) -> Path:
        """Create a zip archive from validated sandboxed files and safe relative entry names."""
        real_zip = self.sandbox.assert_allowed(dst_zip)
        if real_zip.exists():
            raise SandboxError(f"Zip destination already exists (refusing to overwrite): {real_zip}")

        validated_pairs: list[tuple[Path, str]] = []
        for src, arcname in files:
            real_src = self.sandbox.assert_allowed(src)
            self._guard_sensitive(real_src, step_id, "zip", approved_sensitive)
            safe_arc = validate_safe_relative_path(arcname).as_posix()
            validated_pairs.append((real_src, safe_arc))

        if self.dry_run:
            self.journal.record(
                phase="skipped",
                action="zip_dry_run",
                status="skipped",
                reason="Dry run — no archive created.",
                message_en=f"[Dry run] Would create '{real_zip.name}' with {len(validated_pairs)} file(s).",
                message_hi=f"[ड्राई रन] {len(validated_pairs)} फ़ाइल(ों) के साथ '{real_zip.name}' बनाया जाता।",
                step_id=step_id,
                step_type="zip",
                paths=[str(real_zip)],
                meta={"dry_run": True, "file_count": len(validated_pairs)},
            )
            return real_zip

        self.journal.record(
            phase="before",
            action="zip",
            status="pending",
            reason="Preparing to create zip archive.",
            message_en=f"Creating zip archive '{real_zip.name}' ({len(validated_pairs)} file(s)).",
            message_hi=f"'{real_zip.name}' ज़िप फ़ाइल बनाई जा रही है ({len(validated_pairs)} फ़ाइलें)।",
            step_id=step_id,
            step_type="zip",
            paths=[str(real_zip)],
            undo_op={"kind": "zip_created", "irreversible": False, "dst": str(real_zip)},
            meta={"file_count": len(validated_pairs)},
        )
        real_zip.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(real_zip, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            for real_src, safe_arc in validated_pairs:
                zf.write(real_src, arcname=safe_arc)
        digest = sha256_file(real_zip)
        self.journal.record(
            phase="after",
            action="zip",
            status="ok",
            reason="Zip archive created.",
            message_en=f"Created zip archive '{real_zip.name}' with {len(validated_pairs)} file(s).",
            message_hi=f"{len(validated_pairs)} फ़ाइल(ों) के साथ '{real_zip.name}' ज़िप बन गई।",
            step_id=step_id,
            step_type="zip",
            paths=[str(real_zip)],
            undo_op={
                "kind": "zip_created",
                "irreversible": False,
                "dst": str(real_zip),
                "sha256_after": digest,
            },
            meta={"file_count": len(validated_pairs), "size_bytes": real_zip.stat().st_size},
        )
        return real_zip
