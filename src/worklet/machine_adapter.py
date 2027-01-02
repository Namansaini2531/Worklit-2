"""Deterministic, offline machine adapter for imported .worklet workflows (Layer 1 — zero AI).

Maps portable role templates ({downloads}, {lab_folder}, {output_folder}, etc.) to this PC's
real folders inside allowed_folders without ever mutating workflow.json or invoking an AI model.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from .catalogue import compute_risk_summary
from .context import collect_system_profile, detect_known_folders, rank_folder_candidates
from .models import SandboxError
from .sandbox import PathSandbox

_WORD_RE = re.compile(r"[a-z0-9]{2,}")


def _extract_role_hints(role_name: str, workflow: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Collect safe filename/extension hints from workflow metadata & steps referencing role_name."""
    hints: set[str] = set(_WORD_RE.findall(role_name.lower()))
    role_desc = str(workflow.get("roles", {}).get(role_name, {}).get("description", ""))
    for tok in _WORD_RE.findall(role_desc.lower()):
        if tok not in {"folder", "files", "file", "containing", "destination", "temporary", "user", "the", "for", "and", "with"}:
            hints.add(tok)

    exts: set[str] = set()
    marker = "{" + role_name + "}"
    for step in workflow.get("steps", []):
        params = step.get("params", {})
        if not isinstance(params, dict):
            continue
        touches_role = any(isinstance(v, str) and marker in v for v in params.values())
        if not touches_role:
            continue
        pat = params.get("pattern")
        if isinstance(pat, str):
            hints.update(_WORD_RE.findall(pat.lower()))
        for key in ("extensions", "include_extensions"):
            vals = params.get(key)
            if isinstance(vals, list):
                for ext in vals:
                    if isinstance(ext, str) and ext.startswith("."):
                        exts.add(ext.lower())
        for req in params.get("required_items", []) if isinstance(params.get("required_items"), list) else []:
            if isinstance(req, dict):
                if isinstance(req.get("pattern"), str):
                    hints.update(_WORD_RE.findall(req["pattern"].lower()))
                for ext in req.get("extensions", []) if isinstance(req.get("extensions"), list) else []:
                    if isinstance(ext, str) and ext.startswith("."):
                        exts.add(ext.lower())
    return sorted(hints), sorted(exts)


def _is_path_inside_sandbox(path_str: str, sandbox: PathSandbox | None) -> bool:
    if sandbox is None or not path_str:
        return False
    return sandbox.is_allowed(Path(path_str))


def adapt_workflow_for_machine(
    workflow: dict[str, Any],
    *,
    allowed_folders: list[str] | None = None,
    local_only: bool = False,
    system_profile: dict[str, Any] | None = None,
    known_folders: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Compute PC-specific role bindings and compatibility notes deterministically (no AI, no file mutation)."""
    profile = system_profile or collect_system_profile()
    known = known_folders or profile.get("known_folders") or detect_known_folders()
    clean_allowed = [str(Path(f).expanduser()) for f in (allowed_folders or []) if str(f).strip()]
    sandbox: PathSandbox | None = None
    if clean_allowed:
        try:
            sandbox = PathSandbox([Path(f) for f in clean_allowed])
        except SandboxError:
            sandbox = None

    risk_summary = compute_risk_summary(workflow)
    warnings: list[str] = []
    if not clean_allowed:
        warnings.append("No allowed folders are configured yet. Add one in Settings before running.")

    role_resolutions: dict[str, dict[str, Any]] = {}
    suggested_bindings: dict[str, str] = {}
    needs_review_count = 0

    for role_name, role_spec in workflow.get("roles", {}).items():
        hints, exts = _extract_role_hints(role_name, workflow)
        default_known = role_spec.get("default_known_folder")
        known_info = known.get(default_known) if isinstance(default_known, str) else None
        known_inside = bool(known_info and _is_path_inside_sandbox(known_info["path"], sandbox))

        ranked = (
            rank_folder_candidates(
                clean_allowed,
                role_name=role_name,
                hints=hints,
                expected_extensions=exts or None,
            )
            if clean_allowed and sandbox is not None
            else {"candidates": [], "best_match": None, "needs_confirmation": True}
        )

        # Pick binding deterministically while strictly respecting allowed_folders.
        best = ranked.get("best_match")
        if best and (best["score"] >= 0.55 or (not known_inside and best["score"] >= 0.25)):
            selected = best["path"]
            source = "ranked_folder"
            confidence = float(best["score"])
            needs_confirm = bool(ranked["needs_confirmation"])
            onedrive_redirected = bool(known_info and known_info.get("onedrive_redirected") and os.path.normcase(selected).startswith(os.path.normcase(known_info["path"])))
            note = (
                f"Matched by folder/file hints (score {confidence:.2f})."
                if not needs_confirm
                else f"Possible match (score {confidence:.2f}) — please confirm."
            )
        elif known_inside and known_info is not None:
            selected = known_info["path"]
            source = "known_folder"
            confidence = 1.0
            needs_confirm = False
            onedrive_redirected = bool(known_info.get("onedrive_redirected"))
            note = (
                f"Resolved to Windows {default_known} folder (OneDrive redirected)."
                if onedrive_redirected
                else f"Resolved to Windows {default_known} folder."
            )
        elif clean_allowed:
            selected = clean_allowed[0]
            source = "fallback_allowed"
            confidence = 0.0
            needs_confirm = True
            onedrive_redirected = False
            if known_info and not known_inside:
                note = f"Windows {default_known} ({known_info['path']}) is outside allowed folders; defaulted to first allowed folder."
            else:
                note = "No strong content match found inside allowed folders; confirm your target folder."
        else:
            selected = ""
            source = "unbound"
            confidence = 0.0
            needs_confirm = True
            onedrive_redirected = bool(known_info and known_info.get("onedrive_redirected"))
            note = (
                f"Detected {default_known} at {known_info['path']}, but it is not in allowed folders yet."
                if known_info
                else "Add an allowed folder in Settings to bind this role."
            )

        if needs_confirm:
            needs_review_count += 1
        suggested_bindings[role_name] = selected
        role_resolutions[role_name] = {
            "role": role_name,
            "path": selected,
            "source": source,
            "confidence": round(confidence, 3),
            "needs_confirmation": needs_confirm,
            "onedrive_redirected": onedrive_redirected,
            "note": note,
            "candidates": ranked["candidates"],
        }

    # Compatibility checks (read-only, zero mutations).
    browsers = [str(b.get("name", "")) for b in profile.get("browsers", [])]
    has_edge = any("edge" in name.lower() for name in browsers)
    if risk_summary["uses_browser"] and not has_edge:
        warnings.append("This workflow uses browser steps, but Microsoft Edge was not detected on this PC.")

    if risk_summary["uses_model"] and local_only:
        suggested_local = profile.get("model_profile", {}).get("suggested_local_model", "qwen2.5:3b-instruct")
        warnings.append(
            f"Local-only mode is ON. Model steps will use local routing only (suggested model for this PC: {suggested_local})."
        )

    domains = workflow.get("allowed_domains", [])
    uses_mock_portal = any(d == "127.0.0.1:8099" for d in domains)
    if uses_mock_portal:
        warnings.append("Uses local mock portal (127.0.0.1:8099). Make sure the mock portal is running before live browser steps.")

    return {
        "mode": "deterministic",
        "workflow_mutated": False,
        "suggested_bindings": suggested_bindings,
        "role_resolutions": role_resolutions,
        "needs_review_count": needs_review_count,
        "warnings": warnings,
        "compatibility": {
            "uses_browser": risk_summary["uses_browser"],
            "edge_detected": has_edge,
            "uses_model": risk_summary["uses_model"],
            "local_only": local_only,
            "uses_mock_portal": uses_mock_portal,
        },
        "system_summary": {
            "os": f"{profile.get('os', '')} {profile.get('windows_release', '')}".strip(),
            "ram_total_gb": profile.get("ram_total_gb", 0),
            "suggested_local_model": profile.get("model_profile", {}).get("suggested_local_model", ""),
        },
    }
