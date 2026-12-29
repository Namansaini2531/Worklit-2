"""Structural workflow diff, new-permission highlighting, and semver version bumping."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


def bump_version(version: str, part: str = "patch") -> str:
    """Increment a semver string (major.minor.patch)."""
    pieces = version.split(".")
    if len(pieces) != 3 or not all(p.isdigit() for p in pieces):
        return "1.0.1"
    major, minor, patch = int(pieces[0]), int(pieces[1]), int(pieces[2])
    if part == "major":
        return f"{major + 1}.0.0"
    if part == "minor":
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


@dataclass
class PermissionDelta:
    added_read_roles: list[str] = field(default_factory=list)
    added_write_roles: list[str] = field(default_factory=list)
    added_delete_roles: list[str] = field(default_factory=list)
    added_network_domains: list[str] = field(default_factory=list)
    added_external_actions: list[str] = field(default_factory=list)
    added_chain_workflows: list[str] = field(default_factory=list)
    removed_permissions: dict[str, list[str]] = field(default_factory=dict)

    @property
    def has_new_permissions(self) -> bool:
        return any(
            (
                self.added_read_roles,
                self.added_write_roles,
                self.added_delete_roles,
                self.added_network_domains,
                self.added_external_actions,
                self.added_chain_workflows,
            )
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "has_new_permissions": self.has_new_permissions,
            "added": {
                "read_roles": self.added_read_roles,
                "write_roles": self.added_write_roles,
                "delete_roles": self.added_delete_roles,
                "network_domains": self.added_network_domains,
                "external_actions": self.added_external_actions,
                "chain_workflows": self.added_chain_workflows,
            },
            "removed": self.removed_permissions,
        }


def _diff_permissions(old_perms: dict[str, Any], new_perms: dict[str, Any]) -> PermissionDelta:
    def _added(key: str) -> list[str]:
        return sorted(set(new_perms.get(key, [])) - set(old_perms.get(key, [])))

    def _removed(key: str) -> list[str]:
        return sorted(set(old_perms.get(key, [])) - set(new_perms.get(key, [])))

    removed: dict[str, list[str]] = {}
    for key in (
        "read_roles",
        "write_roles",
        "delete_roles",
        "network_domains",
        "external_actions",
        "chain_workflows",
    ):
        rem = _removed(key)
        if rem:
            removed[key] = rem

    return PermissionDelta(
        added_read_roles=_added("read_roles"),
        added_write_roles=_added("write_roles"),
        added_delete_roles=_added("delete_roles"),
        added_network_domains=_added("network_domains"),
        added_external_actions=_added("external_actions"),
        added_chain_workflows=_added("chain_workflows"),
        removed_permissions=removed,
    )


def diff_workflows(old_wf: dict[str, Any], new_wf: dict[str, Any]) -> dict[str, Any]:
    """Compute a human-readable diff between two compiled workflows and highlight new permissions."""
    old_steps = {s["id"]: s for s in old_wf.get("steps", [])}
    new_steps = {s["id"]: s for s in new_wf.get("steps", [])}

    added_steps = [s["id"] for s in new_wf.get("steps", []) if s["id"] not in old_steps]
    removed_steps = [s["id"] for s in old_wf.get("steps", []) if s["id"] not in new_steps]

    modified_steps: list[dict[str, Any]] = []
    for sid, new_step in new_steps.items():
        if sid not in old_steps:
            continue
        old_step = old_steps[sid]
        changed_fields: list[str] = []
        for field_name in ("type", "params", "inputs", "outputs", "risk", "requires_approval", "retry", "repeat_safe", "label"):
            if old_step.get(field_name) != new_step.get(field_name):
                changed_fields.append(field_name)
        if changed_fields:
            modified_steps.append(
                {
                    "id": sid,
                    "changed_fields": changed_fields,
                    "old_risk": old_step.get("risk"),
                    "new_risk": new_step.get("risk"),
                }
            )

    old_order = [s["id"] for s in old_wf.get("steps", []) if s["id"] in new_steps]
    new_order = [s["id"] for s in new_wf.get("steps", []) if s["id"] in old_steps]
    reordered = old_order != new_order

    old_roles = set(old_wf.get("roles", {}).keys())
    new_roles = set(new_wf.get("roles", {}).keys())
    old_domains = set(old_wf.get("allowed_domains", []))
    new_domains = set(new_wf.get("allowed_domains", []))

    perm_delta = _diff_permissions(old_wf.get("permissions", {}), new_wf.get("permissions", {}))

    return {
        "from_version": old_wf.get("version"),
        "to_version": new_wf.get("version"),
        "added_steps": added_steps,
        "removed_steps": removed_steps,
        "modified_steps": modified_steps,
        "reordered": reordered,
        "added_roles": sorted(new_roles - old_roles),
        "removed_roles": sorted(old_roles - new_roles),
        "added_domains": sorted(new_domains - old_domains),
        "removed_domains": sorted(old_domains - new_domains),
        "permissions": perm_delta.to_dict(),
    }
