"""Windows Credential Manager wrapper using keyring (never logs or exports API keys)."""

from __future__ import annotations

from typing import Protocol

from .models import CredentialStoreError

SERVICE_NAME = "Worklet"
_LEGACY_SERVICE_NAME = "Worklit"
ALLOWED_PROVIDERS = frozenset({"gemini", "groq", "openrouter", "ollama", "lmstudio"})


class CredentialBackend(Protocol):
    def get_password(self, service: str, username: str) -> str | None: ...
    def set_password(self, service: str, username: str, password: str) -> None: ...
    def delete_password(self, service: str, username: str) -> None: ...


class _KeyringBackend:
    """Lazy wrapper around Python keyring (Windows Credential Manager on Windows)."""

    def _load(self):
        try:
            import keyring  # type: ignore[import-not-found]
        except ImportError as exc:
            raise CredentialStoreError(
                "The 'keyring' package is not installed. Run 'pip install keyring' to store API keys in Windows Credential Manager."
            ) from exc
        return keyring

    def get_password(self, service: str, username: str) -> str | None:
        kr = self._load()
        return kr.get_password(service, username)

    def set_password(self, service: str, username: str, password: str) -> None:
        kr = self._load()
        kr.set_password(service, username, password)

    def delete_password(self, service: str, username: str) -> None:
        kr = self._load()
        try:
            kr.delete_password(service, username)
        except Exception as exc:  # PasswordDeleteError varies by backend
            if "not found" in str(exc).lower() or "delete" in exc.__class__.__name__.lower():
                return
            raise


class InMemoryCredentialBackend:
    """Test-only backend so unit tests never touch Windows Credential Manager."""

    def __init__(self) -> None:
        self._store: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self._store.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self._store[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        self._store.pop((service, username), None)


def _key_name(provider: str) -> str:
    norm = provider.strip().lower()
    if norm not in ALLOWED_PROVIDERS:
        raise CredentialStoreError(f"Unsupported provider for credentials: {provider!r}")
    return f"provider:{norm}:api_key"


class CredentialStore:
    """High-level API key store. Keys are never returned to the frontend after saving."""

    def __init__(self, backend: CredentialBackend | None = None) -> None:
        self._backend: CredentialBackend = backend or _KeyringBackend()

    def set_api_key(self, provider: str, api_key: str) -> None:
        cleaned = api_key.strip()
        if not cleaned:
            raise CredentialStoreError("API key cannot be empty.")
        self._backend.set_password(SERVICE_NAME, _key_name(provider), cleaned)

    def get_api_key(self, provider: str) -> str | None:
        key_id = _key_name(provider)
        val = self._backend.get_password(SERVICE_NAME, key_id)
        if val:
            return val
        legacy = self._backend.get_password(_LEGACY_SERVICE_NAME, key_id)
        if legacy and legacy.strip():
            # Seamless migration after rename from Worklit -> Worklet (never logs key value).
            self._backend.set_password(SERVICE_NAME, key_id, legacy.strip())
            return legacy.strip()
        return None

    def has_api_key(self, provider: str) -> bool:
        val = self.get_api_key(provider)
        return bool(val and val.strip())

    def delete_api_key(self, provider: str) -> None:
        self._backend.delete_password(SERVICE_NAME, _key_name(provider))
