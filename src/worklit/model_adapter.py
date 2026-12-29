"""Unified ModelAdapter interface for Gemini, Groq, OpenRouter, Ollama, LM Studio, and tests."""

from __future__ import annotations

import json
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Callable
from urllib.parse import urlsplit

import httpx

from .credentials import CredentialStore
from .models import (
    LocalOnlyViolationError,
    MissingApiKeyError,
    ModelError,
    ModelOfflineError,
    ModelRateLimitError,
    ModelResponseError,
)
from .security import redact_text

CLOUD_PROVIDERS = frozenset({"gemini", "groq", "openrouter"})
LOCAL_PROVIDERS = frozenset({"ollama", "lmstudio"})
ALL_PROVIDERS = CLOUD_PROVIDERS | LOCAL_PROVIDERS

DEFAULT_MODELS: dict[str, str] = {
    "gemini": "gemini-2.5-flash",
    "groq": "llama-3.3-70b-versatile",
    "openrouter": "meta-llama/llama-3.3-70b-instruct",
    "ollama": "qwen2.5:7b-instruct",
    "lmstudio": "local-model",
}

DEFAULT_BASE_URLS: dict[str, str] = {
    "gemini": "https://generativelanguage.googleapis.com",
    "groq": "https://api.groq.com/openai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "ollama": "http://127.0.0.1:11434/v1",
    "lmstudio": "http://127.0.0.1:1234/v1",
}


def _is_loopback_url(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return host in {"127.0.0.1", "localhost", "::1"}


def _offline_error(provider: str, detail: str) -> ModelOfflineError:
    safe = redact_text(detail)[:200]
    return ModelOfflineError(
        message_en=(
            f"Could not reach AI provider '{provider}' ({safe}). "
            "Check your internet or local server, or use one of the ready templates."
        ),
        message_hi=(
            f"AI प्रदाता '{provider}' से संपर्क नहीं हो पाया ({safe})। "
            "अपना इंटरनेट या लोकल सर्वर जांचें, या तैयार टेम्पलेट का उपयोग करें।"
        ),
    )


def _rate_limit_error(provider: str) -> ModelRateLimitError:
    return ModelRateLimitError(
        message_en=(
            f"AI provider '{provider}' hit a rate limit (HTTP 429). "
            "Wait briefly, switch providers, or use a ready template."
        ),
        message_hi=(
            f"AI प्रदाता '{provider}' की सीमा पूरी हो गई (HTTP 429)। "
            "थोड़ी देर रुकें, दूसरा प्रदाता चुनें, या तैयार टेम्पलेट इस्तेमाल करें।"
        ),
    )


@dataclass(frozen=True)
class ModelResponse:
    text: str
    provider: str
    model: str
    latency_ms: int


@dataclass(frozen=True)
class ConnectionTestResult:
    ok: bool
    provider: str
    model: str
    latency_ms: int
    message_en: str
    message_hi: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "provider": self.provider,
            "model": self.model,
            "latency_ms": self.latency_ms,
            "message_en": self.message_en,
            "message_hi": self.message_hi,
        }


class ModelAdapter(ABC):
    """Single abstraction behind which every cloud, local, and test model sits."""

    provider: str
    model: str
    is_local: bool

    @abstractmethod
    def generate_json(self, messages: list[dict[str, str]], *, timeout_s: float = 45.0) -> ModelResponse:
        """Send messages and return the raw model text response (expected to be JSON)."""

    def test_connection(self, timeout_s: float = 12.0) -> ConnectionTestResult:
        """Perform a minimal JSON ping to verify connectivity and credentials."""
        ping_messages = [
            {"role": "system", "content": 'Respond with ONLY valid JSON: {"ok": true}'},
            {"role": "user", "content": "Ping"},
        ]
        started = time.perf_counter()
        try:
            resp = self.generate_json(ping_messages, timeout_s=timeout_s)
            latency_ms = int((time.perf_counter() - started) * 1000)
            json.loads(_strip_json_fence(resp.text))
            return ConnectionTestResult(
                ok=True,
                provider=self.provider,
                model=self.model,
                latency_ms=latency_ms,
                message_en=f"Connected to {self.provider} ({self.model}) in {latency_ms} ms.",
                message_hi=f"{self.provider} ({self.model}) से {latency_ms} ms में कनेक्शन सफल रहा।",
            )
        except ModelError as exc:
            latency_ms = int((time.perf_counter() - started) * 1000)
            return ConnectionTestResult(
                ok=False,
                provider=self.provider,
                model=self.model,
                latency_ms=latency_ms,
                message_en=exc.message_en,
                message_hi=exc.message_hi,
            )
        except (ValueError, TypeError):
            latency_ms = int((time.perf_counter() - started) * 1000)
            return ConnectionTestResult(
                ok=False,
                provider=self.provider,
                model=self.model,
                latency_ms=latency_ms,
                message_en=f"{self.provider} responded, but did not return valid JSON.",
                message_hi=f"{self.provider} से उत्तर मिला, लेकिन वह मान्य JSON नहीं था।",
            )


def _strip_json_fence(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 2 and lines[-1].strip() == "```":
            inner = "\n".join(lines[1:-1]).strip()
            if inner:
                return inner
    return text


def _handle_http_status(provider: str, resp: httpx.Response) -> None:
    if resp.status_code == 429:
        raise _rate_limit_error(provider)
    if resp.status_code in {401, 403}:
        raise ModelError(
            message_en=f"Authentication failed for '{provider}' (HTTP {resp.status_code}). Check your saved API key.",
            message_hi=f"'{provider}' के लिए प्रमाणीकरण विफल हुआ (HTTP {resp.status_code})। अपनी सहेजी गई API कुंजी जांचें।",
        )
    if resp.status_code >= 400:
        raise ModelError(
            message_en=f"Provider '{provider}' returned HTTP {resp.status_code}: {redact_text(resp.text)[:180]}",
            message_hi=f"प्रदाता '{provider}' ने HTTP {resp.status_code} लौटाया। कृपया सेटिंग्स जांचें।",
        )


class GeminiAdapter(ModelAdapter):
    """Google Gemini REST adapter (API key sent via header, never in URL)."""

    provider = "gemini"
    is_local = False

    def __init__(
        self,
        *,
        api_key: str,
        model: str | None = None,
        base_url: str | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._api_key = api_key
        self.model = model or DEFAULT_MODELS["gemini"]
        self.base_url = (base_url or DEFAULT_BASE_URLS["gemini"]).rstrip("/")
        self._transport = transport

    def generate_json(self, messages: list[dict[str, str]], *, timeout_s: float = 45.0) -> ModelResponse:
        system_parts = [m["content"] for m in messages if m["role"] == "system"]
        contents = []
        for msg in messages:
            if msg["role"] == "system":
                continue
            role = "model" if msg["role"] == "assistant" else "user"
            contents.append({"role": role, "parts": [{"text": msg["content"]}]})

        body: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
        }
        if system_parts:
            body["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}

        url = f"{self.base_url}/v1beta/models/{self.model}:generateContent"
        headers = {"x-goog-api-key": self._api_key, "Content-Type": "application/json"}
        started = time.perf_counter()
        try:
            with httpx.Client(timeout=timeout_s, transport=self._transport) as client:
                resp = client.post(url, headers=headers, json=body)
        except httpx.HTTPError as exc:
            raise _offline_error(self.provider, exc.__class__.__name__) from exc
        _handle_http_status(self.provider, resp)

        try:
            data = resp.json()
            text = data["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise ModelResponseError(
                message_en="Gemini returned an unexpected response structure.",
                message_hi="Gemini से अप्रत्याशित उत्तर संरचना मिली।",
            ) from exc

        return ModelResponse(
            text=text,
            provider=self.provider,
            model=self.model,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )


class OpenAICompatAdapter(ModelAdapter):
    """Shared adapter for OpenAI-compatible chat endpoints (Groq, OpenRouter, Ollama, LM Studio)."""

    def __init__(
        self,
        *,
        provider: str,
        base_url: str,
        model: str,
        is_local: bool,
        api_key: str | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.provider = provider
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.is_local = is_local
        self._api_key = api_key
        self._transport = transport

    def generate_json(self, messages: list[dict[str, str]], *, timeout_s: float = 45.0) -> ModelResponse:
        url = f"{self.base_url}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
        }
        started = time.perf_counter()
        try:
            with httpx.Client(timeout=timeout_s, transport=self._transport) as client:
                resp = client.post(url, headers=headers, json=body)
        except httpx.HTTPError as exc:
            raise _offline_error(self.provider, exc.__class__.__name__) from exc
        _handle_http_status(self.provider, resp)

        try:
            data = resp.json()
            text = data["choices"][0]["message"]["content"]
            if not isinstance(text, str):
                raise TypeError("message.content is not a string")
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise ModelResponseError(
                message_en=f"Provider '{self.provider}' returned an unexpected response structure.",
                message_hi=f"प्रदाता '{self.provider}' से अप्रत्याशित उत्तर संरचना मिली।",
            ) from exc

        return ModelResponse(
            text=text,
            provider=self.provider,
            model=self.model,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )


class FakeModelAdapter(ModelAdapter):
    """Deterministic fake model for automated tests (never calls the network)."""

    provider = "fake"
    is_local = True

    def __init__(
        self,
        responses: list[str | Exception] | Callable[[list[dict[str, str]]], str | Exception] | None = None,
        *,
        model: str = "fake-json-1",
    ) -> None:
        self.model = model
        self._responses = list(responses) if isinstance(responses, list) else None
        self._fn = responses if callable(responses) else None
        self.calls: list[list[dict[str, str]]] = []

    def generate_json(self, messages: list[dict[str, str]], *, timeout_s: float = 45.0) -> ModelResponse:
        self.calls.append([dict(m) for m in messages])
        if self._fn is not None:
            result = self._fn(messages)
        elif self._responses:
            result = self._responses.pop(0)
        else:
            raise ModelOfflineError(
                message_en="Fake model has no queued response.",
                message_hi="फ़ेक मॉडल के पास कोई अगला उत्तर नहीं है।",
            )
        if isinstance(result, Exception):
            raise result
        return ModelResponse(text=result, provider=self.provider, model=self.model, latency_ms=1)


def build_model_adapter(
    provider: str,
    *,
    model: str | None = None,
    base_url: str | None = None,
    local_only: bool = False,
    credentials: CredentialStore | None = None,
    transport: httpx.BaseTransport | None = None,
) -> ModelAdapter:
    """Create a configured ModelAdapter while enforcing local-only mode and Credential Manager keys."""
    norm = provider.strip().lower()
    if norm not in ALL_PROVIDERS:
        raise ModelError(
            message_en=f"Unsupported AI provider: {provider!r}.",
            message_hi=f"असमर्थित AI प्रदाता: {provider!r}।",
        )

    is_local = norm in LOCAL_PROVIDERS
    resolved_base = (base_url or DEFAULT_BASE_URLS[norm]).rstrip("/")
    resolved_model = (model or "").strip() or DEFAULT_MODELS[norm]

    if local_only:
        if not is_local or not _is_loopback_url(resolved_base):
            raise LocalOnlyViolationError(
                message_en=(
                    f"Local-only mode is ON, so '{norm}' ({resolved_base}) is blocked. "
                    "Switch to Ollama/LM Studio on 127.0.0.1 or turn off local-only mode."
                ),
                message_hi=(
                    f"लोकल-ओनली मोड चालू है, इसलिए '{norm}' रोक दिया गया है। "
                    "127.0.0.1 पर Ollama/LM Studio चुनें या लोकल-ओनली बंद करें।"
                ),
            )

    cred_store = credentials or CredentialStore()
    api_key = None if is_local else cred_store.get_api_key(norm)
    if not is_local and not api_key:
        raise MissingApiKeyError(
            message_en=(
                f"No API key is saved for '{norm}'. Add it in Settings (stored in Windows Credential Manager) "
                "or use one of the ready templates."
            ),
            message_hi=(
                f"'{norm}' के लिए कोई API कुंजी सहेजी नहीं गई है। सेटिंग्स में कुंजी जोड़ें "
                "या तैयार टेम्पलेट का उपयोग करें।"
            ),
        )

    if norm == "gemini":
        return GeminiAdapter(
            api_key=api_key or "",
            model=resolved_model,
            base_url=resolved_base,
            transport=transport,
        )
    return OpenAICompatAdapter(
        provider=norm,
        base_url=resolved_base,
        model=resolved_model,
        is_local=is_local,
        api_key=api_key,
        transport=transport,
    )
