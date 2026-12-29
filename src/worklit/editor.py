"""Model-free manual workflow & step editor. Every change is validated and diffed."""

from __future__ import annotations

import copy
from typing import Any

from .catalogue import validate_and_compile_workflow
from .diff import bump_version, diff_workflows
from .models import SchemaValidationError


def _finalize(old_wf: dict[str, Any], draft: dict[str, Any], source: str = "manual") -> tuple[dict[str, Any], dict[str, Any]]:
    # Strip computed fields before re-compiling as a full workflow; validate_and_compile_workflow always recomputes them.
    compiled = validate_and_compile_workflow(draft, is_model_draft=False, source=source)
    diff = diff_workflows(old_wf, compiled)
    bump_part = "minor" if diff["permissions"]["has_new_permissions"] else "patch"
    compiled["version"] = bump_version(old_wf["version"], bump_part)
    diff = diff_workflows(old_wf, compiled)
    return compiled, diff


def apply_manual_edit(workflow: dict[str, Any], op: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Apply a single structured edit operation without calling any AI model.

    Supported actions:
    - add_step: {action, step, index?}
    - update_step: {action, step_id, patch}
    - remove_step: {action, step_id}
    - reorder_steps: {action, order: [step_id, ...]}
    - upsert_role: {action, role_name, role}
    - remove_role: {action, role_name}
    - set_allowed_domains: {action, domains}
    - update_info: {action, name?, description?, language?}
    """
    action = op.get("action")
    draft = copy.deepcopy(workflow)
    steps: list[dict[str, Any]] = draft["steps"]

    if action == "add_step":
        new_step = copy.deepcopy(op["step"])
        # Fill placeholder defaults so validation always recomputes real risk/approval.
        new_step.setdefault("inputs", [])
        new_step.setdefault("outputs", [])
        new_step.setdefault("risk", "low")
        new_step.setdefault("requires_approval", False)
        new_step.setdefault("retry", 0)
        new_step.setdefault("repeat_safe", False)
        index = op.get("index")
        if isinstance(index, int) and 0 <= index <= len(steps):
            steps.insert(index, new_step)
        else:
            steps.append(new_step)

    elif action == "update_step":
        step_id = op["step_id"]
        patch = op["patch"]
        target = next((s for s in steps if s["id"] == step_id), None)
        if target is None:
            raise SchemaValidationError(f"Step not found: {step_id!r}")
        for key in ("type", "label", "description", "params", "inputs", "outputs", "retry", "repeat_safe"):
            if key in patch:
                target[key] = copy.deepcopy(patch[key])

    elif action == "remove_step":
        step_id = op["step_id"]
        remaining = [s for s in steps if s["id"] != step_id]
        if len(remaining) == len(steps):
            raise SchemaValidationError(f"Step not found: {step_id!r}")
        if not remaining:
            raise SchemaValidationError("A workflow must keep at least one step.")
        draft["steps"] = remaining

    elif action == "reorder_steps":
        order = op["order"]
        by_id = {s["id"]: s for s in steps}
        if len(order) != len(steps) or set(order) != set(by_id):
            raise SchemaValidationError("Reorder list must contain every existing step ID exactly once.")
        draft["steps"] = [by_id[sid] for sid in order]

    elif action == "upsert_role":
        role_name = op["role_name"]
        draft["roles"][role_name] = copy.deepcopy(op["role"])

    elif action == "remove_role":
        role_name = op["role_name"]
        if role_name not in draft["roles"]:
            raise SchemaValidationError(f"Role not found: {role_name!r}")
        del draft["roles"][role_name]

    elif action == "set_allowed_domains":
        draft["allowed_domains"] = [str(d).lower().strip() for d in op["domains"]]

    elif action == "update_info":
        for key in ("name", "description", "language"):
            if key in op:
                draft[key] = op[key]

    else:
        raise SchemaValidationError(f"Unsupported manual edit action: {action!r}")

    return _finalize(workflow, draft)
