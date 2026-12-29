"""Verify RingsAdapter exists as an unimplemented Round 3 boundary."""

from __future__ import annotations

import pytest

from worklit.rings import RingsAdapter, RingsNotAvailableError, UnimplementedRingsAdapter


def test_rings_adapter_is_unimplemented() -> None:
    adapter = UnimplementedRingsAdapter()
    assert isinstance(adapter, RingsAdapter)
    with pytest.raises(RingsNotAvailableError):
        adapter.export_workflow({})
    with pytest.raises(RingsNotAvailableError):
        adapter.import_workflow(b"{}")
    with pytest.raises(RingsNotAvailableError):
        adapter.run_workflow({}, {})
    with pytest.raises(RingsNotAvailableError):
        adapter.get_run_status("run-1")
