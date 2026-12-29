"""Role-based Windows path sandbox enforcing allowed folders and blocking escapes."""

from __future__ import annotations

import os
import re
import stat
from pathlib import Path, PurePosixPath
from typing import Mapping

from .catalogue import ROLE_TEMPLATE_RE
from .models import HardcodedPathError, PathTraversalError, SandboxError, SensitiveFileError
from .security import is_sensitive_filename

_WINDOWS_RESERVED_NAMES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)
_WINDOWS_ABS_OR_DRIVE_RE = re.compile(r"^[a-zA-Z]:")
_UNC_RE = re.compile(r"^\\\\")
_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://")


def _norm_case_str(path: Path) -> str:
    return os.path.normcase(os.path.realpath(str(path)))


def _is_reparse_point(path: Path) -> bool:
    """Return True if path is a symlink or Windows NTFS junction/reparse point."""
    try:
        st = os.lstat(path)
    except OSError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    file_attrs = getattr(st, "st_file_attributes", 0)
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    return bool(file_attrs & reparse_flag)


def _is_within(child_real: str, root_real: str) -> bool:
    try:
        common = os.path.commonpath([child_real, root_real])
    except ValueError:
        # Different drives on Windows.
        return False
    return common == root_real


def validate_segment_name(segment: str) -> None:
    """Reject empty, traversal, separators, reserved Windows device names, ADS colons, and control chars."""
    if not segment or segment in {".", ".."}:
        raise PathTraversalError(f"Invalid or traversal path segment: {segment!r}")
    if "/" in segment or "\\" in segment:
        raise PathTraversalError(f"Path separator rejected in filename segment: {segment!r}")
    if any(ord(ch) < 32 for ch in segment):
        raise PathTraversalError(f"Control character rejected in path segment: {segment!r}")
    if ":" in segment:
        raise PathTraversalError(f"Alternate data stream or drive colon rejected: {segment!r}")
    if segment.endswith((" ", ".")):
        raise PathTraversalError(f"Trailing dot or space rejected on Windows: {segment!r}")
    stem = segment.split(".", 1)[0].upper()
    if stem in _WINDOWS_RESERVED_NAMES:
        raise PathTraversalError(f"Reserved Windows device name rejected: {segment!r}")


def validate_safe_relative_path(rel_path: str) -> PurePosixPath:
    """Validate a relative posix path (used for role subpaths, zip entries, and package paths)."""
    if not rel_path or "\x00" in rel_path:
        raise PathTraversalError(f"Empty or null-byte path rejected: {rel_path!r}")
    if "\\" in rel_path:
        raise PathTraversalError(f"Backslash rejected in relative path: {rel_path!r}")
    if rel_path.startswith("/") or _WINDOWS_ABS_OR_DRIVE_RE.match(rel_path) or _UNC_RE.match(rel_path):
        raise PathTraversalError(f"Absolute path rejected where relative path expected: {rel_path!r}")
    if _SCHEME_RE.match(rel_path):
        raise PathTraversalError(f"URL scheme rejected in path: {rel_path!r}")

    lower_decoded = rel_path.lower()
    if "%2e%2e" in lower_decoded or "%2f" in lower_decoded or "%5c" in lower_decoded:
        raise PathTraversalError(f"Percent-encoded traversal sequence rejected: {rel_path!r}")

    parts = rel_path.split("/")
    for part in parts:
        validate_segment_name(part)
    return PurePosixPath(*parts)


class PathSandbox:
    """Resolves role-based paths and guarantees every access stays inside allowed_roots."""

    def __init__(self, allowed_roots: list[Path | str], role_bindings: Mapping[str, Path | str] | None = None) -> None:
        if not allowed_roots:
            raise SandboxError("PathSandbox requires at least one allowed root folder.")
        self.allowed_roots: tuple[Path, ...] = tuple(
            Path(os.path.realpath(str(Path(root).expanduser()))) for root in allowed_roots
        )
        self._allowed_real: tuple[str, ...] = tuple(os.path.normcase(str(r)) for r in self.allowed_roots)
        self.roles: dict[str, Path] = {}
        if role_bindings:
            for role, target in role_bindings.items():
                self.bind_role(role, target)

    def bind_role(self, role: str, target: Path | str) -> Path:
        """Bind a logical role name to a concrete folder/file strictly inside allowed_roots."""
        resolved = self.assert_allowed(Path(target).expanduser())
        self.roles[role] = resolved
        return resolved

    def assert_allowed(self, candidate: Path | str, *, reject_sensitive: bool = False) -> Path:
        """Resolve symlinks/junctions and verify candidate stays inside allowed_roots."""
        raw_str = str(candidate)
        if not raw_str or "\x00" in raw_str:
            raise PathTraversalError("Empty path or null byte rejected by sandbox.")

        candidate_path = Path(raw_str)
        # Walk existing prefixes to catch symlinks or junctions pointing outside the sandbox.
        abs_lexical = Path(os.path.abspath(str(candidate_path)))
        probe = abs_lexical
        checked: list[Path] = []
        while True:
            checked.append(probe)
            if probe.parent == probe:
                break
            probe = probe.parent
        for ancestor in reversed(checked):
            if _is_reparse_point(ancestor):
                target_real = _norm_case_str(ancestor)
                if not any(_is_within(target_real, root_real) for root_real in self._allowed_real):
                    raise PathTraversalError(
                        f"Symlink or junction escapes allowed folders: {ancestor}"
                    )

        real_str = os.path.realpath(str(abs_lexical))
        real_norm = os.path.normcase(real_str)
        if not any(_is_within(real_norm, root_real) for root_real in self._allowed_real):
            raise SandboxError(f"Path is outside allowed folders: {raw_str}")

        resolved = Path(real_str)
        if reject_sensitive and is_sensitive_filename(resolved):
            raise SensitiveFileError(
                f"Access to sensitive file is blocked without explicit approval: {resolved.name}"
            )
        return resolved

    def resolve_role_ref(self, ref: str, *, reject_sensitive: bool = False) -> Path:
        """Resolve '{role}' or '{role}/sub/path' safely inside both its role root and allowed_roots."""
        if not ref or "\x00" in ref:
            raise PathTraversalError("Empty or null-byte path reference rejected.")
        if _WINDOWS_ABS_OR_DRIVE_RE.match(ref) or _UNC_RE.match(ref) or _SCHEME_RE.match(ref):
            raise HardcodedPathError(f"Absolute path rejected; use a role template: {ref!r}")
        if ref.startswith("/"):
            raise HardcodedPathError(f"Absolute POSIX path rejected; use a role template: {ref!r}")

        match = ROLE_TEMPLATE_RE.match(ref)
        if not match:
            raise PathTraversalError(f"Expected role template '{{role}}' or '{{role}}/subpath', got: {ref!r}")

        role_name, subpath = match.group(1), match.group(2)
        if role_name not in self.roles:
            raise SandboxError(f"Role '{{{role_name}}}' is not bound on this PC.")

        role_root = self.roles[role_name]
        role_root_norm = _norm_case_str(role_root)
        if subpath is None or subpath == "":
            return self.assert_allowed(role_root, reject_sensitive=reject_sensitive)

        safe_rel = validate_safe_relative_path(subpath)
        joined = role_root.joinpath(*safe_rel.parts)
        resolved = self.assert_allowed(joined, reject_sensitive=reject_sensitive)
        if not _is_within(os.path.normcase(str(resolved)), role_root_norm):
            raise PathTraversalError(f"Path escapes role '{{{role_name}}}' root: {ref!r}")
        return resolved

    def is_allowed(self, candidate: Path | str) -> bool:
        try:
            self.assert_allowed(candidate)
            return True
        except SandboxError:
            return False
