"""Tests for ModelAdapter providers, local-only mode, auth headers, and offline/rate-limit errors."""

from __future__ import annotations

import json

import httpx
import pytest

from worklit.credentials import CredentialStore, InMemoryCredentialBackend
from worklit.model_adapter import (
    FakeModelAdapter,
    build_model_adapter,
)
from worklit.models import (
    LocalOnlyViolationError,
    MissingApiKeyError,
    ModelError,
    ModelOfflineError,
    ModelRateLimitError,
)


def _cred_store_with(**keys: str) -> CredentialStore:
    store = CredentialStore(backend=InMemoryCredentialBackend())
    for provider, value in keys.items():
        store.set_api_key(provider, value)
    return store


def test_gemini_adapter_sends_key_in_header_not_url() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}}]},
        )

    adapter = build_model_adapter(
        "gemini",
        credentials=_cred_store_with(gemini="FAKE_GEM_KEY"),
        transport=httpx.MockTransport(handler),
    )
    res = adapter.test_connection()
    assert res.ok is True
    assert len(captured) == 1
    assert "FAKE_GEM_KEY" not in str(captured[0].url)
    assert captured[0].headers["x-goog-api-key"] == "FAKE_GEM_KEY"


@pytest.mark.parametrize("provider", ["groq", "openrouter", "ollama", "lmstudio"])
def test_openai_compat_adapters_work_via_mock_transport(provider: str) -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        body = json.loads(request.content.decode("utf-8"))
        assert body["response_format"] == {"type": "json_object"}
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"ok": true}'}}]},
        )

    creds = _cred_store_with(groq="FAKE_GROQ", openrouter="FAKE_OR")
    adapter = build_model_adapter(provider, credentials=creds, transport=httpx.MockTransport(handler))
    res = adapter.test_connection()
    assert res.ok is True
    assert captured[0].url.path.endswith("/chat/completions")
    if provider in {"groq", "openrouter"}:
        assert captured[0].headers["authorization"].startswith("Bearer FAKE_")
    else:
        assert "authorization" not in captured[0].headers


def test_local_only_blocks_cloud_and_remote_ollama() -> None:
    creds = _cred_store_with(gemini="FAKE_GEM")
    with pytest.raises(LocalOnlyViolationError):
        build_model_adapter("gemini", local_only=True, credentials=creds)
    with pytest.raises(LocalOnlyViolationError):
        build_model_adapter("ollama", base_url="http://10.0.0.9:11434/v1", local_only=True, credentials=creds)
    local_ok = build_model_adapter("ollama", local_only=True, credentials=creds)
    assert local_ok.is_local is True


def test_missing_api_key_offline_rate_limit_and_auth_messages() -> None:
    with pytest.raises(MissingApiKeyError) as exc_info:
        build_model_adapter("groq", credentials=CredentialStore(backend=InMemoryCredentialBackend()))
    assert "templates" in exc_info.value.message_en.lower()
    assert "टेम्पलेट" in exc_info.value.message_hi

    def fail_connect(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    offline_adapter = build_model_adapter("ollama", transport=httpx.MockTransport(fail_connect))
    with pytest.raises(ModelOfflineError) as off_exc:
        offline_adapter.generate_json([{"role": "user", "content": "hi"}])
    assert "template" in off_exc.value.message_en.lower()
    assert "टेम्पलेट" in off_exc.value.message_hi

    test_res = offline_adapter.test_connection()
    assert test_res.ok is False

    def fail_429(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, text="rate limited")

    rl_adapter = build_model_adapter(
        "groq",
        credentials=_cred_store_with(groq="FAKE"),
        transport=httpx.MockTransport(fail_429),
    )
    with pytest.raises(ModelRateLimitError):
        rl_adapter.generate_json([{"role": "user", "content": "hi"}])

    def fail_401(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="invalid key")

    auth_adapter = build_model_adapter(
        "openrouter",
        credentials=_cred_store_with(openrouter="FAKE"),
        transport=httpx.MockTransport(fail_401),
    )
    with pytest.raises(ModelError, match="401"):
        auth_adapter.generate_json([{"role": "user", "content": "hi"}])


def test_fake_adapter_handles_offline_and_bad_json() -> None:
    bad = FakeModelAdapter(responses=["not json at all"])
    res = bad.test_connection()
    assert res.ok is False
    assert "JSON" in res.message_en

    empty = FakeModelAdapter(responses=[])
    assert empty.test_connection().ok is False
