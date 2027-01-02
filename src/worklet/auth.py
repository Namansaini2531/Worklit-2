"""Local server security: per-launch random token and strict Origin checking."""

from __future__ import annotations

import hmac
import secrets
from typing import Iterable


def generate_launch_token() -> str:
    """Create a cryptographically strong random token for this server launch."""
    return secrets.token_urlsafe(32)


def verify_token(expected: str, provided: str | None) -> bool:
    """Constant-time token comparison."""
    if not expected or not provided:
        return False
    return hmac.compare_digest(expected.encode("utf-8"), provided.encode("utf-8"))


def allowed_origins_for_port(port: int, extra_origins: Iterable[str] = ()) -> frozenset[str]:
    """Return exact Origin strings allowed for a local server on 127.0.0.1:<port>."""
    base = {
        f"http://127.0.0.1:{port}",
        f"http://localhost:{port}",
    }
    base.update(origin.rstrip("/") for origin in extra_origins if origin)
    return frozenset(base)


def is_origin_allowed(origin: str | None, allowed_origins: frozenset[str]) -> bool:
    """Validate HTTP Origin header strictly.

    - Absent Origin (e.g., direct local script with token) is allowed; token auth still applies.
    - Present Origin must match an exact allowed loopback origin (rejects 'null', wildcards, external sites).
    """
    if origin is None:
        return True
    normalized = origin.rstrip("/")
    if not normalized or normalized == "null":
        return False
    return normalized in allowed_origins
