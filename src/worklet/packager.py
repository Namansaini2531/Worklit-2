"""Secure .kitbag export and two-stage verified import (no secrets, cookies, profiles, or tampering)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .catalogue import compute_risk_summary, validate_and_compile_workflow
from .config import APP_VERSION, ENGINE_NAME, PACKAGE_EXT, SCHEMA_VERSION, SUPPORTED_PACKAGE_EXTS, WorkletPaths
from .db import WorkletDB
from .journal import utc_now_iso
from .models import SchemaValidationError, SecretViolationError, WorkletError
from .sandbox import PathSandbox, validate_safe_relative_path
from .schemas import validate_against_schema
from .security import contains_secret, is_sensitive_filename
from .workflow_store import WorkflowStore

MAX_ENTRY_BYTES = 5 * 1024 * 1024       # 5 MB per file
MAX_TOTAL_BYTES = 20 * 1024 * 1024      # 20 MB total uncompressed
MAX_ENTRY_COUNT = 100
MAX_COMPRESSION_RATIO = 100.0
MIN_RATIO_CHECK_BYTES = 64 * 1024

_FORBIDDEN_PACKAGE_EXTS = frozenset(
    {".exe", ".dll", ".bat", ".cmd", ".ps1", ".vbs", ".js", ".jse", ".msi", ".scr", ".com", ".pyd", ".so"}
)
_FORBIDDEN_PACKAGE_KEYWORDS = frozenset(
    {"cookies", "login data", "web data", "local state", "edge_default", "browser_profile"}
)
_ALLOWED_ROOT_FILES = frozenset({"manifest.json", "workflow.json", "checksums.json"})
_TEXT_SCAN_EXTS = frozenset({".json", ".txt", ".md", ".csv", ".yaml", ".yml", ".prompt"})
_STAGE_ID_RE = re.compile(r"^stage-[a-f0-9]{12}$")


class PackageError(WorkletError):
    """Raised when a .kitbag package is malformed, unsafe, oversized, or tampered with."""


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(65536):
            digest.update(chunk)
    return digest.hexdigest()


def _is_forbidden_entry_name(rel_posix: str) -> str | None:
    lower = rel_posix.lower()
    if is_sensitive_filename(rel_posix):
        return f"Sensitive filename rejected in package: {rel_posix!r}"
    for kw in _FORBIDDEN_PACKAGE_KEYWORDS:
        if kw in lower:
            return f"Browser profile/cookie artifact rejected in package: {rel_posix!r}"
    ext = Path(rel_posix).suffix.lower()
    if ext in _FORBIDDEN_PACKAGE_EXTS:
        return f"Executable file type rejected in package: {rel_posix!r}"
    if rel_posix not in _ALLOWED_ROOT_FILES and not rel_posix.startswith(("prompts/", "samples/")):
        return f"Unexpected path outside manifest/workflow/checksums/prompts/samples: {rel_posix!r}"
    return None


def _check_no_secrets_in_bytes(rel_posix: str, data: bytes) -> None:
    if Path(rel_posix).suffix.lower() not in _TEXT_SCAN_EXTS:
        return
    text = data.decode("utf-8", errors="ignore")
    if contains_secret(text):
        raise SecretViolationError(
            f"Potential secret, API key, bearer token, or password detected inside package entry '{rel_posix}'."
        )


def _is_zip_symlink(info: zipfile.ZipInfo) -> bool:
    # Unix external_attr high 16 bits store file type bits.
    mode = (info.external_attr >> 16) & 0o170000
    return mode == stat.S_IFLNK


def export_kitbag(
    workflow: dict[str, Any],
    dst_path: Path,
    *,
    prompts: dict[str, str] | None = None,
    samples: dict[str, bytes] | None = None,
    author: str | None = None,
) -> Path:
    """Export a validated workflow into a single verified .kitbag zip archive.

    Guarantees:
    - Re-validates workflow and recomputes risk/permissions strictly in code.
    - Contains manifest.json, workflow.json, prompts/, samples/, checksums.json.
    - Refuses secrets, API keys, cookies, browser profiles, or traversal paths.
    """
    compiled = validate_and_compile_workflow(workflow, is_model_draft=False)
    risk_summary = compute_risk_summary(compiled)

    prompt_files: dict[str, bytes] = {}
    for raw_name, content in (prompts or {}).items():
        safe = validate_safe_relative_path(f"prompts/{raw_name.lstrip('/')}").as_posix()
        err = _is_forbidden_entry_name(safe)
        if err:
            raise PackageError(err)
        raw_bytes = content.encode("utf-8")
        _check_no_secrets_in_bytes(safe, raw_bytes)
        prompt_files[safe] = raw_bytes

    sample_files: dict[str, bytes] = {}
    for raw_name, raw_bytes in (samples or {}).items():
        safe = validate_safe_relative_path(f"samples/{raw_name.lstrip('/')}").as_posix()
        err = _is_forbidden_entry_name(safe)
        if err:
            raise PackageError(err)
        if len(raw_bytes) > MAX_ENTRY_BYTES:
            raise PackageError(f"Sample '{safe}' exceeds max entry size ({MAX_ENTRY_BYTES} bytes).")
        _check_no_secrets_in_bytes(safe, raw_bytes)
        sample_files[safe] = raw_bytes

    manifest: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "id": compiled["id"],
        "name": compiled["name"],
        "version": compiled["version"],
        "description": compiled["description"],
        "created_at": utc_now_iso(),
        "entry": "workflow.json",
        "roles": compiled["roles"],
        "permissions": compiled["permissions"],
        "allowed_domains": compiled["allowed_domains"],
        "risk_summary": risk_summary,
        "has_prompts": bool(prompt_files),
        "has_samples": bool(sample_files),
        "compatibility": {
            "os": "windows",
            "min_app_version": APP_VERSION,
            "engine": ENGINE_NAME,
        },
    }
    if author:
        manifest["author"] = author[:120]
    validate_against_schema("manifest", manifest)

    workflow_bytes = json.dumps(compiled, ensure_ascii=False, indent=2).encode("utf-8")
    manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    _check_no_secrets_in_bytes("workflow.json", workflow_bytes)
    _check_no_secrets_in_bytes("manifest.json", manifest_bytes)

    payload_files: dict[str, bytes] = {
        "manifest.json": manifest_bytes,
        "workflow.json": workflow_bytes,
        **prompt_files,
        **sample_files,
    }
    if not prompt_files:
        payload_files["prompts/.gitkeep"] = b""
    if not sample_files:
        payload_files["samples/.gitkeep"] = b""
    total_size = sum(len(v) for v in payload_files.values())
    if total_size > MAX_TOTAL_BYTES:
        raise PackageError(f"Package exceeds max total uncompressed size ({MAX_TOTAL_BYTES} bytes).")

    checksums = {
        "schema_version": SCHEMA_VERSION,
        "algorithm": "sha256",
        "files": {name: _sha256_bytes(data) for name, data in sorted(payload_files.items())},
    }
    validate_against_schema("checksums", checksums)
    checksums_bytes = json.dumps(checksums, ensure_ascii=False, indent=2).encode("utf-8")

    out_path = Path(dst_path)
    if out_path.suffix.lower() not in SUPPORTED_PACKAGE_EXTS:
        out_path = out_path.with_suffix(PACKAGE_EXT)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(out_path.suffix + ".tmp")

    with zipfile.ZipFile(tmp_path, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name in sorted(payload_files):
            zf.writestr(name, payload_files[name])
        zf.writestr("checksums.json", checksums_bytes)

    os.replace(tmp_path, out_path)
    return out_path


@dataclass(frozen=True)
class StagedImport:
    stage_id: str
    stage_dir: Path
    manifest: dict[str, Any]
    workflow: dict[str, Any]
    risk_summary: dict[str, Any]
    files: list[str]

    def to_review_dict(
        self,
        allowed_folders: list[str] | None = None,
        *,
        local_only: bool = False,
    ) -> dict[str, Any]:
        from .machine_adapter import adapt_workflow_for_machine

        adaptation = adapt_workflow_for_machine(
            self.workflow,
            allowed_folders=allowed_folders,
            local_only=local_only,
        )
        return {
            "stage_id": self.stage_id,
            "manifest": self.manifest,
            "workflow": self.workflow,
            "risk_summary": self.risk_summary,
            "permissions": self.workflow["permissions"],
            "roles": self.workflow["roles"],
            "allowed_domains": self.workflow["allowed_domains"],
            "files": self.files,
            "suggested_bindings": adaptation["suggested_bindings"],
            "machine_adaptation": adaptation,
            "default_accept": False,
        }


def _safe_extract_zip(kitbag_path: Path, stage_dir: Path) -> list[str]:
    """Safely extract zip contents to stage_dir with traversal, symlink, secret, and bomb checks."""
    if not kitbag_path.is_file():
        raise PackageError(f"Package file not found: {kitbag_path}")
    if kitbag_path.stat().st_size > MAX_TOTAL_BYTES:
        raise PackageError("Package archive exceeds maximum allowed file size.")
    if not zipfile.is_zipfile(kitbag_path):
        raise PackageError("Invalid .kitbag file: not a valid zip archive.")

    stage_sandbox = PathSandbox([stage_dir])
    extracted_files: list[str] = []
    seen_names: set[str] = set()
    total_written = 0

    with zipfile.ZipFile(kitbag_path, mode="r") as zf:
        infos = zf.infolist()
        if len(infos) > MAX_ENTRY_COUNT:
            raise PackageError(f"Package contains too many entries ({len(infos)} > {MAX_ENTRY_COUNT}).")

        for info in infos:
            raw_name = info.filename
            if info.is_dir():
                continue
            if _is_zip_symlink(info):
                raise PackageError(f"Symlink entry rejected in package: {raw_name!r}")

            safe_rel = validate_safe_relative_path(raw_name).as_posix()
            if safe_rel in seen_names:
                raise PackageError(f"Duplicate entry rejected in package: {safe_rel!r}")
            seen_names.add(safe_rel)

            forbidden = _is_forbidden_entry_name(safe_rel)
            if forbidden:
                raise PackageError(forbidden)

            # Zip-bomb check from header first, then strict streaming byte count.
            if info.file_size > MAX_ENTRY_BYTES:
                raise PackageError(f"Entry '{safe_rel}' exceeds max uncompressed size ({MAX_ENTRY_BYTES} bytes).")
            if info.compress_size > 0 and info.file_size > MIN_RATIO_CHECK_BYTES:
                ratio = info.file_size / info.compress_size
                if ratio > MAX_COMPRESSION_RATIO:
                    raise PackageError(f"Suspicious compression ratio ({ratio:.1f}x) on '{safe_rel}'.")

            dest = stage_sandbox.assert_allowed(stage_dir.joinpath(*safe_rel.split("/")))
            dest.parent.mkdir(parents=True, exist_ok=True)

            chunks: list[bytes] = []
            entry_bytes = 0
            with zf.open(info, mode="r") as src_fh:
                while chunk := src_fh.read(65536):
                    entry_bytes += len(chunk)
                    total_written += len(chunk)
                    if entry_bytes > MAX_ENTRY_BYTES:
                        raise PackageError(f"Entry '{safe_rel}' exceeded {MAX_ENTRY_BYTES} bytes during extraction.")
                    if total_written > MAX_TOTAL_BYTES:
                        raise PackageError(f"Package exceeded total extracted limit ({MAX_TOTAL_BYTES} bytes).")
                    chunks.append(chunk)

            data = b"".join(chunks)
            _check_no_secrets_in_bytes(safe_rel, data)
            dest.write_bytes(data)
            extracted_files.append(safe_rel)

    return sorted(extracted_files)


def _verify_staged_package(stage_dir: Path, extracted_files: list[str]) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    required = {"manifest.json", "workflow.json", "checksums.json"}
    missing = required - set(extracted_files)
    if missing:
        raise PackageError(f"Package missing required file(s): {sorted(missing)}")

    # 1. Verify checksums schema and exact 1:1 file coverage + SHA-256 digests.
    try:
        checksums = json.loads((stage_dir / "checksums.json").read_text(encoding="utf-8"))
        validate_against_schema("checksums", checksums)
    except (ValueError, SchemaValidationError) as exc:
        raise PackageError(f"Invalid checksums.json: {exc}") from exc

    expected_files = checksums["files"]
    actual_non_checksum = {f for f in extracted_files if f != "checksums.json"}
    if set(expected_files.keys()) != actual_non_checksum:
        extra = sorted(actual_non_checksum - set(expected_files.keys()))
        absent = sorted(set(expected_files.keys()) - actual_non_checksum)
        raise PackageError(
            f"Checksum manifest mismatch (extra={extra}, missing={absent}). Package may be tampered."
        )

    for rel_path, expected_digest in expected_files.items():
        actual_digest = _sha256_file(stage_dir.joinpath(*rel_path.split("/")))
        if actual_digest != expected_digest:
            raise PackageError(f"Checksum mismatch for '{rel_path}'. Package was modified or corrupted.")

    # 2. Validate manifest.json and workflow.json schemas + catalogue + recomputed risk/permissions.
    try:
        manifest = json.loads((stage_dir / "manifest.json").read_text(encoding="utf-8"))
        validate_against_schema("manifest", manifest)
    except (ValueError, SchemaValidationError) as exc:
        raise PackageError(f"Invalid manifest.json: {exc}") from exc

    try:
        raw_wf = json.loads((stage_dir / "workflow.json").read_text(encoding="utf-8"))
        compiled = validate_and_compile_workflow(raw_wf, is_model_draft=False, source="imported")
    except (ValueError, SchemaValidationError, SecretViolationError, WorkletError) as exc:
        raise PackageError(f"Invalid workflow.json: {exc}") from exc

    recomputed_summary = compute_risk_summary(compiled)

    # 3. Refuse manifests that misrepresent identity, domains, permissions, or risk!
    checks = [
        (manifest["id"] == compiled["id"], "id"),
        (manifest["version"] == compiled["version"], "version"),
        (manifest["allowed_domains"] == compiled["allowed_domains"], "allowed_domains"),
        (manifest["permissions"] == compiled["permissions"], "permissions"),
        (manifest["roles"] == compiled["roles"], "roles"),
        (manifest["risk_summary"] == recomputed_summary, "risk_summary"),
    ]
    mismatches = [label for ok, label in checks if not ok]
    if mismatches:
        raise PackageError(
            f"Manifest does not match verified workflow ({', '.join(mismatches)}). Package refused."
        )

    return manifest, compiled, recomputed_summary


def stage_import_kitbag(kitbag_path: Path, paths: WorkletPaths) -> StagedImport:
    """Extract and verify a .kitbag into a temporary staging folder WITHOUT installing it yet."""
    paths.ensure_dirs()
    stage_id = f"stage-{uuid.uuid4().hex[:12]}"
    stage_dir = (paths.temp / stage_id).resolve()
    stage_dir.mkdir(parents=True, exist_ok=True)
    try:
        extracted = _safe_extract_zip(Path(kitbag_path), stage_dir)
        manifest, compiled, risk_summary = _verify_staged_package(stage_dir, extracted)
    except Exception:
        shutil.rmtree(stage_dir, ignore_errors=True)
        raise
    return StagedImport(
        stage_id=stage_id,
        stage_dir=stage_dir,
        manifest=manifest,
        workflow=compiled,
        risk_summary=risk_summary,
        files=extracted,
    )


def _load_stage_dir(stage_id: str, paths: WorkletPaths) -> Path:
    if not _STAGE_ID_RE.match(stage_id):
        raise PackageError(f"Invalid import stage id: {stage_id!r}")
    sandbox = PathSandbox([paths.temp])
    stage_dir = sandbox.assert_allowed(paths.temp / stage_id)
    if not stage_dir.is_dir():
        raise PackageError("Staged import no longer exists or has already been processed.")
    return stage_dir


def cancel_import_stage(stage_id: str, paths: WorkletPaths) -> None:
    """Cancel a staged import and remove its temporary extracted folder."""
    stage_dir = _load_stage_dir(stage_id, paths)
    shutil.rmtree(stage_dir, ignore_errors=True)


def commit_import_kitbag(
    stage_id: str,
    paths: WorkletPaths,
    db: WorkletDB,
    *,
    accepted: bool = False,
    role_bindings: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Atomically install a previously staged & verified package after explicit user consent."""
    stage_dir = _load_stage_dir(stage_id, paths)
    if not accepted:
        shutil.rmtree(stage_dir, ignore_errors=True)
        raise PackageError("Import cancelled (explicit acceptance is required).")

    try:
        extracted = sorted(
            p.relative_to(stage_dir).as_posix()
            for p in stage_dir.rglob("*")
            if p.is_file()
        )
        manifest, compiled, _risk = _verify_staged_package(stage_dir, extracted)

        # Persist metadata + role mapping hint for this PC, then atomically save workflow JSON.
        store = WorkflowStore(paths, db)
        now = utc_now_iso()
        compiled["metadata"] = {
            "source": "imported",
            "created_at": now,
            "updated_at": now,
            **({"author": manifest["author"]} if "author" in manifest else {}),
        }
        saved = store.save(compiled, source="imported")

        # Atomically move prompts/ and samples/ assets into workflows/<id>_assets/ if present.
        assets_src_dirs = [stage_dir / d for d in ("prompts", "samples") if (stage_dir / d).is_dir()]
        if assets_src_dirs:
            assets_dst = paths.workflows / f"{saved['id']}_assets"
            assets_tmp = paths.temp / f"assets-{uuid.uuid4().hex[:8]}"
            assets_tmp.mkdir(parents=True, exist_ok=True)
            for sdir in assets_src_dirs:
                shutil.copytree(sdir, assets_tmp / sdir.name)
            if assets_dst.exists():
                shutil.rmtree(assets_dst)
            os.replace(assets_tmp, assets_dst)

        if role_bindings:
            db.set_setting(f"role_bindings:{saved['id']}", dict(role_bindings))
        return saved
    finally:
        shutil.rmtree(stage_dir, ignore_errors=True)
