"""Strict browser domain allowlist enforcement (including redirects and subresource guards)."""

from __future__ import annotations

from urllib.parse import urljoin, urlsplit

from .catalogue import is_url_domain_allowed, normalize_url_authority
from .journal import RunJournal
from .models import SchemaValidationError, SecretViolationError, WorkletError


class DomainBlockedError(WorkletError):
    """Raised when browser navigation or redirect targets a domain outside allowed_domains."""

    def __init__(self, url: str, reason: str) -> None:
        super().__init__(f"Blocked navigation to disallowed URL {url!r}: {reason}")
        self.url = url
        self.reason = reason


class DomainGuard:
    """Validates every top-level navigation, redirect hop, and request URL against manifest allowed_domains."""

    def __init__(self, allowed_domains: list[str] | set[str], journal: RunJournal | None = None) -> None:
        self.allowed_domains: frozenset[str] = frozenset(d.strip().lower() for d in allowed_domains if d.strip())
        self.journal = journal

    def check_url(self, url: str, *, step_id: str | None = None, is_redirect: bool = False) -> str:
        """Return url if permitted; otherwise log and raise DomainBlockedError."""
        cleaned = (url or "").strip()
        if not cleaned:
            self._block(cleaned, "Empty URL.", step_id=step_id, is_redirect=is_redirect)

        parsed = urlsplit(cleaned)
        if parsed.scheme not in {"http", "https"}:
            self._block(
                cleaned,
                f"Scheme '{parsed.scheme or 'none'}' is forbidden (only http/https allowed).",
                step_id=step_id,
                is_redirect=is_redirect,
            )

        try:
            authority = normalize_url_authority(cleaned)
            allowed = is_url_domain_allowed(cleaned, self.allowed_domains)
        except (SchemaValidationError, SecretViolationError) as exc:
            self._block(cleaned, str(exc), step_id=step_id, is_redirect=is_redirect)
            raise  # unreachable

        if not allowed:
            kind = "redirect" if is_redirect else "navigation"
            self._block(
                cleaned,
                f"Domain '{authority}' is not declared in workflow allowed_domains ({kind}).",
                step_id=step_id,
                is_redirect=is_redirect,
            )
        return cleaned

    def check_redirect(
        self,
        from_url: str,
        location_header: str,
        *,
        step_id: str | None = None,
    ) -> str:
        """Resolve relative/absolute Location header and validate the destination domain."""
        resolved = urljoin(from_url, location_header)
        return self.check_url(resolved, step_id=step_id, is_redirect=True)

    def _block(self, url: str, reason: str, *, step_id: str | None, is_redirect: bool) -> None:
        if self.journal is not None:
            action = "browser_redirect_blocked" if is_redirect else "browser_domain_blocked"
            label_en = "redirect" if is_redirect else "navigation"
            label_hi = "रीडायरेक्ट" if is_redirect else "नेविगेशन"
            self.journal.record(
                phase="blocked",
                action=action,
                status="blocked",
                reason=reason,
                message_en=f"Blocked {label_en} to '{url}' — domain is not in the allowed list.",
                message_hi=f"'{url}' पर {label_hi} रोक दिया गया — यह डोमेन अनुमत सूची में नहीं है।",
                step_id=step_id,
                step_type="browser_goto",
                paths=[url] if url else [],
                meta={"is_redirect": is_redirect},
            )
        raise DomainBlockedError(url, reason)
