"""State enums, reasons, and data structures for Worklit's adaptive browser engine."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class BrowserState(str, Enum):
    HEADLESS = "HEADLESS"
    HEADED = "HEADED"
    WAITING_FOR_USER = "WAITING_FOR_USER"


class BrowserPreference(str, Enum):
    AUTO = "auto"        # Default headless; switch to headed when needed, then return to headless
    HIDDEN = "hidden"    # Prefer headless (still hands over to headed on login/OTP/CAPTCHA/payment!)
    VISIBLE = "visible"  # Stay headed throughout the run


class SwitchReason(str, Enum):
    LOGIN_WALL = "login_page"
    OTP_REQUIRED = "otp_page"
    CAPTCHA_DETECTED = "captcha_page"
    PAYMENT_PAGE = "payment_page"
    ELEMENT_FAILED_TWICE = "element_failed_twice"
    FINAL_SUBMIT_REVIEW = "final_submit_review"
    USER_WATCH = "user_watch"
    HANDOVER_COMPLETE = "handover_complete"
    USER_PREFERENCE_VISIBLE = "user_preference_visible"


HUMAN_GATE_REASONS = frozenset(
    {
        SwitchReason.LOGIN_WALL,
        SwitchReason.OTP_REQUIRED,
        SwitchReason.CAPTCHA_DETECTED,
        SwitchReason.PAYMENT_PAGE,
        SwitchReason.FINAL_SUBMIT_REVIEW,
    }
)


class ReceiptStatus(str, Enum):
    RECEIPT_FOUND = "receipt_found"
    NO_RECEIPT = "no_receipt"
    UNCLEAR = "unclear"


@dataclass(frozen=True)
class CandidateElement:
    """Code-supplied clickable/input candidate for safe model disambiguation."""

    index: int
    role: str
    label: str
    text: str
    tag: str = ""
    disabled: bool = False

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "role": self.role,
            "label": self.label[:120],
            "text": self.text[:160],
            "tag": self.tag,
            "disabled": self.disabled,
        }


@dataclass(frozen=True)
class PageSnapshot:
    """Sanitized snapshot of the current page for gate detection and receipt checking."""

    url: str
    title: str
    visible_text: str
    has_password_input: bool = False
    has_otp_input: bool = False
    has_captcha_marker: bool = False
    has_payment_marker: bool = False
    candidates: tuple[CandidateElement, ...] = ()


@dataclass(frozen=True)
class BrowserCheckpoint:
    """State saved strictly on disk inside %LOCALAPPDATA%\\Kitbag\\state\\checkpoints\\ at a step boundary."""

    run_id: str
    workflow_id: str
    next_step_index: int
    completed_step_ids: list[str]
    repeat_safe_step_ids: list[str]
    url: str
    target_mode: str  # "HEADLESS" | "HEADED"
    reason: str
    storage_state: dict[str, Any] = field(default_factory=dict)
    submitted_step_ids: list[str] = field(default_factory=list)
    uploaded_step_ids: list[str] = field(default_factory=list)
    saved_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "BrowserCheckpoint":
        return cls(
            run_id=str(data["run_id"]),
            workflow_id=str(data["workflow_id"]),
            next_step_index=int(data["next_step_index"]),
            completed_step_ids=list(data.get("completed_step_ids", [])),
            repeat_safe_step_ids=list(data.get("repeat_safe_step_ids", [])),
            url=str(data["url"]),
            target_mode=str(data["target_mode"]),
            reason=str(data.get("reason", "")),
            storage_state=dict(data.get("storage_state", {})),
            submitted_step_ids=list(data.get("submitted_step_ids", [])),
            uploaded_step_ids=list(data.get("uploaded_step_ids", [])),
            saved_at=str(data.get("saved_at", "")),
        )


@dataclass(frozen=True)
class ReceiptCheckResult:
    status: ReceiptStatus
    receipt_text: str = ""
    url: str = ""
