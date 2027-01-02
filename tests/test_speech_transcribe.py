"""Tests for in-memory audio transcription via Gemini/Groq and /api/speech/transcribe."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from worklet.credentials import CredentialStore, InMemoryCredentialBackend
from worklet.models import LocalOnlyViolationError, MissingApiKeyError
from worklet.server import create_app
from worklet.speech import MAX_AUDIO_BYTES, normalize_audio_mime, transcribe_audio


def _mem_creds(mapping: dict[str, str]) -> CredentialStore:
    backend = InMemoryCredentialBackend()
    store = CredentialStore(backend=backend)
    for prov, key in mapping.items():
        store.set_api_key(prov, key)
    return store


def test_normalize_audio_mime_strips_codec_and_rejects_bad() -> None:
    assert normalize_audio_mime("audio/webm;codecs=opus") == "audio/webm"
    assert normalize_audio_mime("AUDIO/OGG; codecs=opus") == "audio/ogg"
    with pytest.raises(ValueError):
        normalize_audio_mime("application/octet-stream")


def test_gemini_transcription_uses_header_key_and_parses_json() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["key_header"] = request.headers.get("x-goog-api-key")
        body = json.loads(request.content.decode("utf-8"))
        captured["mime"] = body["contents"][0]["parts"][1]["inlineData"]["mimeType"]
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [{"text": '{"transcript": "Organize my lab folder"}'}]
                        }
                    }
                ]
            },
        )

    res = transcribe_audio(
        b"\x1a\x45\xdf\xa3dummy-webm",
        mime_type="audio/webm;codecs=opus",
        language="en",
        routes=[{"provider": "gemini", "model": "gemini-3.5-flash-lite"}],
        credentials=_mem_creds({"gemini": "fake-gem-key-123"}),
        transport=httpx.MockTransport(handler),
    )
    assert res.transcript == "Organize my lab folder"
    assert res.provider == "gemini"
    assert captured["key_header"] == "fake-gem-key-123"
    assert "fake-gem-key-123" not in str(captured["url"])
    assert captured["mime"] == "audio/webm"


def test_groq_transcription_and_gemini_failover() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if "generativelanguage.googleapis.com" in str(request.url):
            return httpx.Response(400, json={"error": {"message": "audio unsupported on model"}})
        return httpx.Response(200, json={"text": "माझे फोल्डर नीट लावा"})

    res = transcribe_audio(
        b"dummy-audio",
        mime_type="audio/ogg",
        language="mr",
        routes=[
            {"provider": "gemini", "model": "custom-text-model"},
            {"provider": "groq", "model": "llama-3.3-70b-versatile"},
        ],
        credentials=_mem_creds({"gemini": "k-gem", "groq": "k-groq"}),
        transport=httpx.MockTransport(handler),
    )
    assert res.provider == "groq"
    assert res.transcript == "माझे फोल्डर नीट लावा"
    assert len(calls) >= 2


def test_local_only_and_missing_key_blocked() -> None:
    with pytest.raises(LocalOnlyViolationError):
        transcribe_audio(
            b"abc",
            mime_type="audio/webm",
            language="en",
            routes=[{"provider": "gemini", "model": "gemini-2.5-flash"}],
            credentials=_mem_creds({"gemini": "k-gem"}),
            local_only=True,
        )

    with pytest.raises(MissingApiKeyError):
        transcribe_audio(
            b"abc",
            mime_type="audio/webm",
            language="en",
            routes=[{"provider": "ollama", "model": "qwen2.5:3b"}],
            credentials=_mem_creds({}),
        )


def test_api_transcribe_endpoint_token_mime_and_size_guards(tmp_path: Path) -> None:
    app = create_app(
        data_dir=str(tmp_path / "app"),
        launch_token="tok-speech",
        credentials=_mem_creds({}),
    )
    client = TestClient(app)

    unauth = client.post(
        "/api/speech/transcribe",
        files={"audio": ("test.webm", b"abc", "audio/webm")},
        data={"language": "en"},
    )
    assert unauth.status_code == 401

    headers = {"X-Worklet-Token": "tok-speech"}
    bad_mime = client.post(
        "/api/speech/transcribe",
        headers=headers,
        files={"audio": ("test.exe", b"MZ123", "application/x-msdownload")},
        data={"language": "en"},
    )
    assert bad_mime.status_code == 422

    too_big = client.post(
        "/api/speech/transcribe",
        headers=headers,
        files={"audio": ("big.webm", b"0" * (MAX_AUDIO_BYTES + 1), "audio/webm")},
        data={"language": "en"},
    )
    assert too_big.status_code == 413

    no_key = client.post(
        "/api/speech/transcribe",
        headers=headers,
        files={"audio": ("ok.webm", b"0123456789", "audio/webm")},
        data={"language": "en"},
    )
    assert no_key.status_code == 503
