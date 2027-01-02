"""Tests for DomainGuard allowlist checks including redirects, schemes, and journal logging."""

from __future__ import annotations

import pytest

from worklet.domain_guard import DomainBlockedError, DomainGuard
from worklet.journal import RunJournal


def test_domain_guard_allows_exact_manifest_domains(journal: RunJournal) -> None:
    guard = DomainGuard(["127.0.0.1:8099", "portal.example.edu"], journal=journal)
    assert guard.check_url("http://127.0.0.1:8099/login") == "http://127.0.0.1:8099/login"
    assert guard.check_url("https://portal.example.edu/upload") == "https://portal.example.edu/upload"
    assert guard.check_redirect("http://127.0.0.1:8099/login", "/upload") == "http://127.0.0.1:8099/upload"


@pytest.mark.parametrize(
    "bad_url",
    [
        "https://evil.example.invalid/collect",
        "http://127.0.0.1:9000/other-port",
        "https://portal.example.edu.evil.com/phish",
        "file:///C:/Windows/System32/drivers/etc/hosts",
        "javascript:alert(1)",
        "data:text/html,<h1>evil</h1>",
        "http://user:pass@127.0.0.1:8099/login",
        "",
    ],
)
def test_domain_guard_blocks_and_logs(journal: RunJournal, bad_url: str) -> None:
    guard = DomainGuard(["127.0.0.1:8099", "portal.example.edu"], journal=journal)
    with pytest.raises(DomainBlockedError):
        guard.check_url(bad_url)

    last = journal.read_entries()[-1]
    assert last["phase"] == "blocked"
    assert last["status"] == "blocked"


def test_domain_guard_blocks_cross_domain_redirect(journal: RunJournal) -> None:
    guard = DomainGuard(["127.0.0.1:8099"], journal=journal)
    with pytest.raises(DomainBlockedError):
        guard.check_redirect("http://127.0.0.1:8099/redirect-evil", "https://evil.example.invalid/collect")

    last = journal.read_entries()[-1]
    assert last["action"] == "browser_redirect_blocked"
    assert last["meta"]["is_redirect"] is True
