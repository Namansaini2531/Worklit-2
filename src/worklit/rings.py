"""Unimplemented RingsAdapter boundary reserved for INCURSION Round 3.

IMPORTANT:
Worklit currently runs exclusively on its own local execution engine.
Rings access is provided only to Round 3 finalists, so this module intentionally
defines NO Rings API calls, endpoints, tokens, or serialization formats.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class RingsNotAvailableError(NotImplementedError):
    """Raised whenever Rings integration is invoked before Round 3."""


class RingsAdapter(ABC):
    """Future adapter interface for running or exchanging Worklit workflows on Rings."""

    @abstractmethod
    def export_workflow(self, workflow: dict[str, Any]) -> bytes:
        """Convert a validated Worklit workflow into a Rings-native representation."""

    @abstractmethod
    def import_workflow(self, payload: bytes) -> dict[str, Any]:
        """Convert a Rings-native workflow payload into a Worklit workflow dict."""

    @abstractmethod
    def run_workflow(self, workflow: dict[str, Any], role_bindings: dict[str, str]) -> str:
        """Submit a workflow for execution on Rings and return a run identifier."""

    @abstractmethod
    def get_run_status(self, run_id: str) -> dict[str, Any]:
        """Fetch status metadata for a run previously started via run_workflow."""


class UnimplementedRingsAdapter(RingsAdapter):
    """Default placeholder adapter that fails explicitly without inventing Rings APIs."""

    _MSG = (
        "Rings integration is not implemented in this prototype. "
        "Worklit runs on its local engine until Round 3 Rings access is provided."
    )

    def export_workflow(self, workflow: dict[str, Any]) -> bytes:
        raise RingsNotAvailableError(self._MSG)

    def import_workflow(self, payload: bytes) -> dict[str, Any]:
        raise RingsNotAvailableError(self._MSG)

    def run_workflow(self, workflow: dict[str, Any], role_bindings: dict[str, str]) -> str:
        raise RingsNotAvailableError(self._MSG)

    def get_run_status(self, run_id: str) -> dict[str, Any]:
        raise RingsNotAvailableError(self._MSG)
