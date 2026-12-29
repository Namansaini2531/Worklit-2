"""Security helpers: secret redaction, sensitive-file detection, metadata sanitization."""

from __future__ import annotations

import fnmatch
import re
from pathlib import PurePath
from typing import Any

REDACTED = "[REDACTED]"

# Basename patterns treated as sensitive (e.g. blocked-action demo targets .env).
SENSITIVE_FILENAME_PATTERNS: tuple[str, ...] = (
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "*.pfx",
    "*.p12",
    "*.kdbx",
    "id_rsa",
    "id_rsa.*",
    "id_ed25519",
    "id_ed25519.*",
    "credentials.json",
    "secrets.json",
    "cookies",
    "cookies.sqlite",
    "login data",
    "web data",
    ".npmrc",
    ".pypirc",
    ".git-credentials",
)

# Metadata keys stripped from journal entries so file contents and secrets never leak.
FORBIDDEN_META_KEYS: frozenset[str] = frozenset(
    {
        "content",
        "contents",
        "file_content",
        "raw_content",
        "snippet",
        "text",
        "body",
        "html",
        "dom",
        "page_text",
        "password",
        "passwd",
        "pwd",
        "secret",
        "api_key",
        "apikey",
        "access_token",
        "refresh_token",
        "token",
        "auth",
        "authorization",
        "cookie",
        "cookies",
        "session",
        "session_id",
        "private_key",
        "credential",
        "credentials",
        "otp",
    }
)

# Patterns for secrets that must never appear in logs, packages, or UI payloads.
_SECRET_VALUE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
    re.compile(r"sk-[0-9A-Za-z\-_]{16,}"),
    re.compile(r"gsk_[0-9A-Za-z]{16,}"),
    re.compile(r"gh[pousr]_[0-9A-Za-z]{20,}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9\-._~+/]+=*"),
    re.compile(r"(?i)(password|passwd|pwd|api[_-]?key|secret|token)\s*[:=]\s*[^\s,;\"']+"),
)

# Field hints forbidden for browser_fill (Rule 9: never type, store, or log passwords).
PASSWORD_FIELD_PATTERN = re.compile(
    r"(?i)\b(pass(word|wd)?|pwd|otp|one[-_ ]?time|totp|2fa|mfa|pin|cvv|cvc|secret|api[-_ ]?key|token)\b"
)

# Strip control characters except tab/newline? For logs we collapse CR/LF to spaces too.
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")


def is_sensitive_filename(path_or_name: str | PurePath) -> bool:
    """Return True if the filename matches known secret/credential file patterns."""
    name = PurePath(str(path_or_name)).name.lower()
    if not name:
        return False
    return any(fnmatch.fnmatchcase(name, pattern) for pattern in SENSITIVE_FILENAME_PATTERNS)


def is_password_like_field(target: str) -> bool:
    """Return True if a browser form field target appears to hold a password, OTP, or secret."""
    return bool(PASSWORD_FIELD_PATTERN.search(target))


def contains_secret(value: str) -> bool:
    """Return True if value matches any known API key, token, bearer, or password assignment pattern."""
    return any(pattern.search(value) for pattern in _SECRET_VALUE_PATTERNS)


def redact_text(value: str) -> str:
    """Mask known API keys, tokens, bearer values, and password assignments."""
    text = _CONTROL_CHARS_RE.sub(" ", value)
    for pattern in _SECRET_VALUE_PATTERNS:
        text = pattern.sub(REDACTED, text)
    return text


def sanitize_meta(
    meta: dict[str, Any] | None,
    *,
    max_depth: int = 3,
    max_items: int = 32,
    max_str_len: int = 240,
) -> dict[str, Any]:
    """Return a JSON-safe copy of meta with forbidden keys dropped and secrets redacted."""
    if not meta:
        return {}
    return _sanitize_mapping(meta, depth=0, max_depth=max_depth, max_items=max_items, max_str_len=max_str_len)


def _sanitize_mapping(
    mapping: dict[Any, Any],
    *,
    depth: int,
    max_depth: int,
    max_items: int,
    max_str_len: int,
) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    for raw_key, raw_val in mapping.items():
        if len(clean) >= max_items:
            break
        key = str(raw_key)
        if key.lower() in FORBIDDEN_META_KEYS:
            continue
        clean[key] = _sanitize_value(
            raw_val,
            depth=depth + 1,
            max_depth=max_depth,
            max_items=max_items,
            max_str_len=max_str_len,
        )
    return clean


def _sanitize_value(
    value: Any,
    *,
    depth: int,
    max_depth: int,
    max_items: int,
    max_str_len: int,
) -> Any:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        redacted = redact_text(value)
        if len(redacted) > max_str_len:
            return redacted[:max_str_len] + "..."
        return redacted
    if depth >= max_depth:
        return redact_text(str(value))[:max_str_len]
    if isinstance(value, dict):
        return _sanitize_mapping(
            value,
            depth=depth,
            max_depth=max_depth,
            max_items=max_items,
            max_str_len=max_str_len,
        )
    if isinstance(value, (list, tuple)):
        return [
            _sanitize_value(
                item,
                depth=depth + 1,
                max_depth=max_depth,
                max_items=max_items,
                max_str_len=max_str_len,
            )
            for item in list(value)[:max_items]
        ]
    return redact_text(str(value))[:max_str_len]
