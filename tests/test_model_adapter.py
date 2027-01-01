"""Tests for ModelAdapter providers, local-only mode, auth headers, and offline/rate-limit errors."""

from __future__ import annotations

import json

import httpx
import pytest

from worklit.credentials import CredentialStore, InMemoryCredentialBackend
from worklit.model_adapter import (
    FakeModelAdapter,
    RoutingModelAdapter,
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
        if request.method == "GET":
            return httpx.Response(200, json={"name": "models/gemini-2.5-flash"})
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
    assert captured[0].method == "GET"
    assert "/v1beta/models/gemini-2.5-flash" in captured[0].url.path
    assert "FAKE_GEM_KEY" not in str(captured[0].url)
    assert captured[0].headers["x-goog-api-key"] == "FAKE_GEM_KEY"

    gen = adapter.generate_json([{"role": "user", "content": "ping"}])
    assert gen.text == '{"ok": true}'
    assert captured[1].method == "POST"
    assert "FAKE_GEM_KEY" not in str(captured[1].url)
    assert captured[1].headers["x-goog-api-key"] == "FAKE_GEM_KEY"


@pytest.mark.parametrize("provider", ["groq", "openrouter", "ollama", "lmstudio"])
def test_openai_compat_adapters_work_via_mock_transport(provider: str) -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        if request.method == "GET":
            return httpx.Response(200, json={"data": []})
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
    assert captured[0].method == "GET"
    assert captured[0].url.path.endswith("/models")
    gen = adapter.generate_json([{"role": "user", "content": "ping"}])
    assert gen.text == '{"ok": true}'
    assert captured[1].url.path.endswith("/chat/completions")
    if provider in {"groq", "openrouter"}:
        assert captured[0].headers["authorization"].startswith("Bearer FAKE_")
        assert captured[1].headers["authorization"].startswith("Bearer FAKE_")
    else:
        assert "authorization" not in captured[0].headers
        assert "authorization" not in captured[1].headers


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


def test_list_models_gemini_filters_generate_content_and_openai_parses_data() -> None:
    def gem_handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url.path.endswith("/v1beta/models")
        assert "FAKE_GEM" not in str(request.url)
        assert request.headers["x-goog-api-key"] == "FAKE_GEM"
        return httpx.Response(
            200,
            json={
                "models": [
                    {
                        "name": "models/embedding-001",
                        "displayName": "Embedding",
                        "supportedGenerationMethods": ["embedContent"],
                    },
                    {
                        "name": "models/gemini-2.5-pro",
                        "displayName": "Gemini 2.5 Pro",
                        "supportedGenerationMethods": ["generateContent"],
                    },
                    {
                        "name": "models/gemini-2.5-flash",
                        "displayName": "Gemini 2.5 Flash",
                        "supportedGenerationMethods": ["generateContent"],
                    },
                ]
            },
        )

    gem = build_model_adapter(
        "gemini",
        credentials=_cred_store_with(gemini="FAKE_GEM"),
        transport=httpx.MockTransport(gem_handler),
    )
    gem_list = gem.list_models()
    assert gem_list.ok is True
    assert [m.id for m in gem_list.models] == ["gemini-2.5-flash", "gemini-2.5-pro"]

    def groq_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/models")
        return httpx.Response(200, json={"data": [{"id": "llama-3.3-70b-versatile"}, {"id": "mixtral-8x7b-32768"}]})

    groq = build_model_adapter(
        "groq",
        credentials=_cred_store_with(groq="FAKE_GROQ"),
        transport=httpx.MockTransport(groq_handler),
    )
    groq_list = groq.list_models()
    assert groq_list.ok is True
    assert [m.id for m in groq_list.models] == ["llama-3.3-70b-versatile", "mixtral-8x7b-32768"]


def test_routing_adapter_fails_over_in_priority_order_and_respects_local_only() -> None:
    primary = FakeModelAdapter(responses=[ModelRateLimitError("429 hit", "सीमा पूरी")])
    primary.provider = "gemini"
    primary.model = "gemini-2.5-flash"

    fallback_1 = FakeModelAdapter(responses=[ModelOfflineError("timeout", "टाइमआउट")])
    fallback_1.provider = "groq"
    fallback_1.model = "llama-3.3-70b-versatile"

    fallback_2 = FakeModelAdapter(responses=['{"ok": true}'])
    fallback_2.provider = "ollama"
    fallback_2.model = "qwen2.5:7b-instruct"

    router = RoutingModelAdapter(
        [
            {"provider": "gemini", "model": "gemini-2.5-flash"},
            {"provider": "groq", "model": "llama-3.3-70b-versatile"},
            {"provider": "ollama", "model": "qwen2.5:7b-instruct"},
        ],
        adapters_override=[primary, fallback_1, fallback_2],
    )
    resp = router.generate_json([{"role": "user", "content": "hi"}])
    assert resp.text == '{"ok": true}'
    assert router.last_route is not None
    assert router.last_route["provider"] == "ollama"
    assert router.last_route["attempt_index"] == 2
    assert len(router.last_route["fallbacks_used"]) == 2

    # Local-only skips cloud routes and picks local ollama directly.
    local_router = RoutingModelAdapter(
        [
            {"provider": "gemini", "model": "gemini-2.5-flash"},
            {"provider": "ollama", "model": "qwen2.5:7b-instruct"},
        ],
        local_only=True,
        credentials=_cred_store_with(gemini="FAKE_GEM"),
    )
    built = local_router._iter_adapters()
    assert len(built) == 1 and built[0].provider == "ollama"


def test_settings_model_routes_and_models_api(tmp_path) -> None:
    from fastapi.testclient import TestClient
    from worklit.server import create_app

    app = create_app(
        data_dir=str(tmp_path / "data"),
        launch_token="rt-tok",
        credentials=_cred_store_with(gemini="FAKE_GEM"),
    )
    client = TestClient(app)
    h = {"X-Worklit-Token": "rt-tok"}

    save = client.post(
        "/api/settings",
        headers=h,
        json={
            "model_routes": [
                {"provider": "gemini", "model": "gemini-2.5-flash", "base_url": ""},
                {"provider": "groq", "model": "llama-3.3-70b-versatile", "base_url": ""},
                {"provider": "ollama", "model": "qwen2.5:7b-instruct", "base_url": ""},
            ]
        },
    )
    assert save.status_code == 200
    data = save.json()
    assert data["provider"] == "gemini"
    assert data["model"] == "gemini-2.5-flash"
    assert len(data["model_routes"]) == 3

    # Reject unsupported provider inside model_routes.
    bad = client.post(
        "/api/settings",
        headers=h,
        json={"model_routes": [{"provider": "evil_ai", "model": "x"}]},
    )
    assert bad.status_code == 422

    # Missing key for groq returns graceful ok=False bilingual message on /api/providers/models.
    miss = client.post("/api/providers/models", headers=h, json={"provider": "groq"})
    assert miss.status_code == 200
    assert miss.json()["ok"] is False
    assert miss.json()["models"] == []
