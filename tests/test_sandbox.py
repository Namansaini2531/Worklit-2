"""Tests for Windows path sandbox, traversal guards, reserved names, and junction escapes."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from worklit.models import HardcodedPathError, PathTraversalError, SandboxError, SensitiveFileError
from worklit.sandbox import PathSandbox, validate_safe_relative_path


def test_valid_role_resolution(sandbox: PathSandbox, allowed_workspace: dict[str, Path]) -> None:
    target = sandbox.resolve_role_ref("{lab_folder}/report.pdf")
    assert target == (allowed_workspace["lab"] / "report.pdf").resolve()
    assert sandbox.is_allowed(target) is True


@pytest.mark.parametrize(
    "ref",
    [
        "{lab_folder}/../../evil.txt",
        "{lab_folder}/sub/../../../outside/secret.txt",
        "{lab_folder}/../output/cross_role.txt",
        "{lab_folder}/%2e%2e/evil.txt",
        "{lab_folder}/CON.txt",
        "{lab_folder}/NUL",
        "{lab_folder}/file.txt:hiddenstream",
        "{lab_folder}/trailing.",
        "{lab_folder}/sub\\file.txt",
        r"C:\Windows\System32\cmd.exe",
        r"\\server\share\evil",
        "/etc/passwd",
        "file:///C:/secret.txt",
        "{missing_role}/a.txt",
    ],
)
def test_sandbox_blocks_traversal_and_unsafe_paths(sandbox: PathSandbox, ref: str) -> None:
    with pytest.raises((PathTraversalError, HardcodedPathError, SandboxError)):
        sandbox.resolve_role_ref(ref)


def test_assert_allowed_blocks_outside_and_dotdot(sandbox: PathSandbox, allowed_workspace: dict[str, Path]) -> None:
    evil = allowed_workspace["lab"] / ".." / ".." / "outside" / "secret.txt"
    with pytest.raises(SandboxError):
        sandbox.assert_allowed(evil)
    assert sandbox.is_allowed(allowed_workspace["outside"] / "secret.txt") is False


def test_sensitive_file_guard(sandbox: PathSandbox, allowed_workspace: dict[str, Path]) -> None:
    env_file = allowed_workspace["lab"] / ".env"
    env_file.write_text("API_KEY=synthetic_only\n", encoding="utf-8")
    with pytest.raises(SensitiveFileError):
        sandbox.resolve_role_ref("{lab_folder}/.env", reject_sensitive=True)


def test_validate_safe_relative_path_rejects_evil_entries() -> None:
    assert validate_safe_relative_path("prompts/planner.txt").as_posix() == "prompts/planner.txt"
    for bad in ("../../evil", "/abs/path", "sub\\file", "a/b/../c", "C:/foo", "CON"):
        with pytest.raises(PathTraversalError):
            validate_safe_relative_path(bad)


def test_windows_junction_escape_blocked(sandbox: PathSandbox, allowed_workspace: dict[str, Path]) -> None:
    secret = allowed_workspace["outside"] / "outside_secret.txt"
    secret.write_text("synthetic secret", encoding="utf-8")
    junction = allowed_workspace["lab"] / "escape_link"

    proc = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(junction), str(allowed_workspace["outside"])],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0 or not junction.exists():
        pytest.skip("Directory junction creation unavailable in this environment.")

    try:
        with pytest.raises((PathTraversalError, SandboxError)):
            sandbox.resolve_role_ref("{lab_folder}/escape_link/outside_secret.txt")
    finally:
        # Remove only the junction link itself, never its target contents.
        subprocess.run(["cmd", "/c", "rmdir", str(junction)], capture_output=True, check=False)
    assert secret.exists()
