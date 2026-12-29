"""Local workflow persistence with validation on both save and load."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .catalogue import compute_risk_summary, validate_and_compile_workflow
from .config import WorklitPaths
from .db import WorklitDB
from .journal import utc_now_iso
from .models import SchemaValidationError, WorkflowNotFoundError
from .sandbox import PathSandbox

WORKFLOW_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")


class WorkflowStore:
    """Stores compiled workflows as JSON in %LOCALAPPDATA%\\Kitbag\\workflows and indexes them in SQLite."""

    def __init__(self, paths: WorklitPaths, db: WorklitDB) -> None:
        self.paths = paths.ensure_dirs()
        self.db = db
        self._sandbox = PathSandbox([self.paths.workflows])

    def _path_for(self, workflow_id: str) -> Path:
        if not WORKFLOW_ID_RE.match(workflow_id):
            raise SchemaValidationError(f"Invalid workflow id: {workflow_id!r}")
        return self._sandbox.assert_allowed(self.paths.workflows / f"{workflow_id}.json")

    def save(self, raw_workflow: dict[str, Any], *, is_model_draft: bool = False, source: str | None = None) -> dict[str, Any]:
        compiled = validate_and_compile_workflow(raw_workflow, is_model_draft=is_model_draft, source=source)
        now = utc_now_iso()
        meta = dict(compiled.get("metadata", {}))
        meta.setdefault("created_at", now)
        meta["updated_at"] = now
        if source is not None:
            meta["source"] = source
        meta.setdefault("source", "manual")
        compiled["metadata"] = meta

        target = self._path_for(compiled["id"])
        tmp = target.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(compiled, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(target)

        summary = compute_risk_summary(compiled)
        self.db.upsert_workflow(
            workflow_id=compiled["id"],
            name=compiled["name"],
            version=compiled["version"],
            max_risk=summary["max_risk"],
            source=meta["source"],
            path=str(target.name),
        )
        return compiled

    def load(self, workflow_id: str) -> dict[str, Any]:
        target = self._path_for(workflow_id)
        if not target.is_file():
            raise WorkflowNotFoundError(f"Workflow not found: {workflow_id!r}")
        raw = json.loads(target.read_text(encoding="utf-8"))
        # Re-validate on load so tampered on-disk files with unknown step types are rejected.
        return validate_and_compile_workflow(raw, is_model_draft=False)

    def list_all(self) -> list[dict[str, Any]]:
        return self.db.list_workflows()

    def delete(self, workflow_id: str) -> None:
        target = self._path_for(workflow_id)
        if target.exists():
            target.unlink()
        with self.db._connect() as conn:
            conn.execute("DELETE FROM workflows WHERE id = ?", (workflow_id,))
