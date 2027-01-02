"""Tests for CredentialStore using an in-memory backend (never touches Windows Credential Manager)."""

from __future__ import annotations

import pytest

from worklet.credentials import CredentialStore, InMemoryCredentialBackend
from worklet.models import CredentialStoreError


def test_credential_store_crud_and_validation() -> None:
    store = CredentialStore(backend=InMemoryCredentialBackend())
    assert store.has_api_key("gemini") is False

    store.set_api_key("gemini", "  synthetic-key-value  ")
    assert store.has_api_key("gemini") is True
    assert store.get_api_key("gemini") == "synthetic-key-value"

    store.delete_api_key("gemini")
    assert store.has_api_key("gemini") is False

    with pytest.raises(CredentialStoreError):
        store.set_api_key("gemini", "   ")
    with pytest.raises(CredentialStoreError):
        store.set_api_key("unknown_provider", "abc")
