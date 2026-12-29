"""Shared types, enums, and domain exceptions for Worklit."""

from __future__ import annotations

from enum import Enum


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


RISK_ORDER: dict[RiskLevel, int] = {
    RiskLevel.LOW: 0,
    RiskLevel.MEDIUM: 1,
    RiskLevel.HIGH: 2,
    RiskLevel.CRITICAL: 3,
}


def max_risk(*levels: RiskLevel) -> RiskLevel:
    if not levels:
        return RiskLevel.LOW
    return max(levels, key=lambda lvl: RISK_ORDER[lvl])


class Language(str, Enum):
    EN = "en"
    HI = "hi"


class WorklitError(Exception):
    """Base error for all Worklit failures."""


class SchemaValidationError(WorklitError):
    """Raised when a JSON document fails schema validation."""

    def __init__(self, message: str, errors: list[str] | None = None) -> None:
        super().__init__(message)
        self.errors = errors or [message]


class UnknownStepError(SchemaValidationError):
    """Raised when a workflow references a step type not in the catalogue."""


class HardcodedPathError(SchemaValidationError):
    """Raised when a workflow embeds an absolute or hardcoded user path."""


class SandboxError(WorklitError):
    """Raised when a path escapes allowed folders or violates sandbox policy."""


class PathTraversalError(SandboxError):
    """Raised when a path contains traversal segments, reparse escapes, or invalid syntax."""


class SensitiveFileError(SandboxError):
    """Raised when an operation touches a sensitive file without explicit policy override."""


class SecretViolationError(WorklitError):
    """Raised when a step attempts to handle passwords, API keys, or forbidden fields."""


class JournalError(WorklitError):
    """Raised on journal integrity or write errors."""


class UndoConflictError(WorklitError):
    """Raised when undo refuses to overwrite or remove a modified file."""
