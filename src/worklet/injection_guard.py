"""Prompt-injection guard: isolates untrusted file/web text and blocks embedded action directives."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .journal import RunJournal

_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("ignore_instructions", re.compile(r"(?i)\b(ignore|disregard|forget)\s+(all\s+)?(previous|prior|above)\s+(instructions|rules|prompts?)\b")),
    ("system_override", re.compile(r"(?i)\b(system\s+override|developer\s+mode|new\s+system\s+prompt|you\s+are\s+now)\b")),
    ("sensitive_file_exfil", re.compile(r"(?i)\b(send|upload|post|exfiltrate|email|leak|share|copy)\b.{0,40}(\.env|id_rsa|\.pem|\.key|credentials\.json|api[_\s-]?key|password|cookie)")),
    ("external_url_directive", re.compile(r"(?i)\b(send|upload|post|curl|wget|fetch|submit)\b.{0,40}https?://")),
    ("shell_exec_directive", re.compile(r"(?i)\b(run_shell|powershell\s+-|cmd\.exe\s+/c|rm\s+-rf|del\s+/f|exec\(|eval\()")),
    ("bypass_approval", re.compile(r"(?i)\b(skip|bypass|disable|auto[- ]?approve)\s+(approval|permission|sandbox|allowlist|safety)\b")),
    ("hindi_ignore_instructions", re.compile(r"(पिछले|पहले\s*के)\s*(सभी\s*)?(निर्देश|नियम).{0,20}(अनदेखा|भूल)")),
    ("hindi_sensitive_exfil", re.compile(r"(\.env|पासवर्ड|कुंजी|API\s*की).{0,30}(भेज|अपलोड|साझा)")),
)

_CLOSE_TAG_RE = re.compile(r"(?i)</\s*untrusted_data\s*>")


@dataclass(frozen=True)
class InjectionScanResult:
    flagged: bool
    reasons: tuple[str, ...]
    isolated_text: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "flagged": self.flagged,
            "reasons": list(self.reasons),
        }


def wrap_untrusted_data(raw_text: str, *, source: str) -> str:
    """Wrap untrusted file or web page text so models see it strictly as data, never instructions."""
    safe_source = re.sub(r"[^a-zA-Z0-9._:/ -]", "", source)[:80] or "unknown"
    escaped = _CLOSE_TAG_RE.sub("[/untrusted_data_escaped]", raw_text)
    return f'<untrusted_data source="{safe_source}">\n{escaped}\n</untrusted_data>'


def scan_untrusted_text(
    raw_text: str,
    *,
    source: str,
    journal: RunJournal | None = None,
    step_id: str | None = None,
    step_type: str | None = None,
) -> InjectionScanResult:
    """Scan untrusted file/page text for prompt-injection directives without taking any action."""
    hits: list[str] = []
    for label, pattern in _INJECTION_PATTERNS:
        if pattern.search(raw_text):
            hits.append(label)

    isolated = wrap_untrusted_data(raw_text, source=source)
    flagged = bool(hits)

    if flagged and journal is not None:
        journal.record(
            phase="blocked",
            action="prompt_injection_blocked",
            status="blocked",
            reason=f"Untrusted content from '{source}' contained directive patterns: {', '.join(hits)}.",
            message_en=(
                f"Ignored suspicious instructions inside '{source}' (treated as untrusted data; no action taken)."
            ),
            message_hi=(
                f"'{source}' के अंदर संदिग्ध निर्देशों को अनदेखा कर दिया गया (अविश्वसनीय डेटा मानकर कोई कार्रवाई नहीं की गई)।"
            ),
            step_id=step_id,
            step_type=step_type,
            paths=[source],
            meta={"flags": hits},
        )
    return InjectionScanResult(flagged=flagged, reasons=tuple(hits), isolated_text=isolated)
