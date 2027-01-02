"""Adaptive browser engine with HEADLESS / HEADED / WAITING_FOR_USER states and safe relaunch."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .browser_backend import (
    AmbiguousElementError,
    BrowserBackend,
    ElementNotFoundError,
)
from .browser_models import (
    BrowserCheckpoint,
    BrowserPreference,
    BrowserState,
    PageSnapshot,
    ReceiptCheckResult,
    ReceiptStatus,
    SwitchReason,
)
from .domain_guard import DomainGuard
from .journal import RunJournal, utc_now_iso
from .model_adapter import ModelAdapter
from .models import SandboxError, SecretViolationError, SensitiveFileError, WorkletError
from .page_inspector import (
    check_for_receipt,
    choose_candidate_with_model,
    detect_human_gate,
)
from .sandbox import PathSandbox, validate_segment_name
from .security import is_password_like_field, is_sensitive_filename

_REASON_LABELS_EN: dict[str, str] = {
    "login_page": "login page detected",
    "otp_page": "OTP verification required",
    "captcha_page": "CAPTCHA / anti-bot check detected (handed over to user)",
    "payment_page": "payment page detected",
    "element_failed_twice": "element lookup failed twice",
    "final_submit_review": "final submit review requires your approval",
    "user_watch": "user pressed Watch",
    "handover_complete": "human handover finished; returning to background mode",
    "user_preference_visible": "browser mode set to Visible",
}

_REASON_LABELS_HI: dict[str, str] = {
    "login_page": "लॉगिन पृष्ठ मिला",
    "otp_page": "OTP सत्यापन आवश्यक है",
    "captcha_page": "CAPTCHA / जांच मिली (उपयोगकर्ता को नियंत्रण सौंपा गया)",
    "payment_page": "भुगतान पृष्ठ मिला",
    "element_failed_twice": "तत्व दो बार नहीं मिला",
    "final_submit_review": "अंतिम सबमिट समीक्षा के लिए आपकी अनुमति ज़रूरी है",
    "user_watch": "उपयोगकर्ता ने Watch दबाया",
    "handover_complete": "हैंडओवर पूरा हुआ; पृष्ठभूमि मोड पर लौट रहे हैं",
    "user_preference_visible": "ब्राउज़र मोड Visible पर सेट है",
}


class BrowserActionPausedError(WorkletError):
    """Raised cleanly when execution pauses in WAITING_FOR_USER for login, approval, or receipt check."""

    def __init__(self, reason: SwitchReason, message_en: str, message_hi: str) -> None:
        super().__init__(message_en)
        self.reason = reason
        self.message_en = message_en
        self.message_hi = message_hi


@dataclass
class EngineRunState:
    next_step_index: int = 0
    completed_step_ids: list[str] = field(default_factory=list)
    repeat_safe_step_ids: list[str] = field(default_factory=list)
    submitted_step_ids: list[str] = field(default_factory=list)
    uploaded_step_ids: list[str] = field(default_factory=list)
    last_replay_step_ids: list[str] = field(default_factory=list)
    failure_counts: dict[str, int] = field(default_factory=dict)


class BrowserEngine:
    """Controls browser mode transitions safely at step boundaries with checkpoint/restore."""

    def __init__(
        self,
        *,
        backend: BrowserBackend,
        profile_dir: Path,
        checkpoint_dir: Path,
        domain_guard: DomainGuard,
        journal: RunJournal,
        run_id: str,
        workflow_id: str,
        preference: BrowserPreference = BrowserPreference.AUTO,
        sandbox: PathSandbox | None = None,
        model_adapter: ModelAdapter | None = None,
    ) -> None:
        self.backend = backend
        self.profile_dir = Path(profile_dir).resolve()
        self.checkpoint_dir = Path(checkpoint_dir).resolve()
        self.checkpoint_dir.mkdir(parents=True, exist_ok=True)
        self.domain_guard = domain_guard
        self.journal = journal
        self.run_id = run_id
        self.workflow_id = workflow_id
        self.preference = preference
        self.sandbox = sandbox
        self.model_adapter = model_adapter

        self.state: BrowserState = (
            BrowserState.HEADED if preference == BrowserPreference.VISIBLE else BrowserState.HEADLESS
        )
        self.active_mode: BrowserState = self.state  # Tracks launched window mode (HEADLESS | HEADED)
        self.run_state = EngineRunState()
        self.last_pause_reason: SwitchReason | None = None
        self._in_action = False
        self._pending_switch: tuple[BrowserState, SwitchReason] | None = None
        self._checkpoint_sandbox = PathSandbox([self.checkpoint_dir])

    @property
    def checkpoint_path(self) -> Path:
        filename = f"{self.run_id}.json"
        validate_segment_name(filename)
        return self._checkpoint_sandbox.assert_allowed(self.checkpoint_dir / filename)

    def start(self, *, storage_state: dict[str, Any] | None = None) -> None:
        headless = self.active_mode == BrowserState.HEADLESS
        self.backend.launch(
            headless=headless,
            profile_dir=self.profile_dir,
            storage_state=storage_state,
            domain_guard=self.domain_guard,
        )
        self.journal.record(
            phase="info",
            action="browser_started",
            status="ok",
            reason=f"Launched persistent Edge profile in {self.active_mode.value} mode.",
            message_en=f"Browser started in {self.active_mode.value} mode using Kitbag's dedicated profile.",
            message_hi=f"Kitbag के अलग प्रोफ़ाइल के साथ ब्राउज़र {self.active_mode.value} मोड में शुरू हुआ।",
            meta={"mode": self.active_mode.value, "preference": self.preference.value},
        )

    def close(self) -> None:
        self.backend.close()

    def request_watch(self) -> bool:
        """Handle user pressing Watch. Switches immediately only at a step boundary."""
        if self._in_action:
            self._pending_switch = (BrowserState.HEADED, SwitchReason.USER_WATCH)
            return False
        if self.active_mode != BrowserState.HEADED:
            self.switch_mode(BrowserState.HEADED, SwitchReason.USER_WATCH)
        return True

    def save_checkpoint(self, *, target_mode: BrowserState, reason: SwitchReason) -> BrowserCheckpoint:
        url = self.backend.current_url()
        if url:
            self.domain_guard.check_url(url)
        storage = self.backend.export_storage_state()
        cp = BrowserCheckpoint(
            run_id=self.run_id,
            workflow_id=self.workflow_id,
            next_step_index=self.run_state.next_step_index,
            completed_step_ids=list(self.run_state.completed_step_ids),
            repeat_safe_step_ids=list(self.run_state.repeat_safe_step_ids),
            url=url,
            target_mode=target_mode.value,
            reason=reason.value,
            storage_state=storage,
            submitted_step_ids=list(self.run_state.submitted_step_ids),
            uploaded_step_ids=list(self.run_state.uploaded_step_ids),
            saved_at=utc_now_iso(),
        )
        target = self.checkpoint_path
        tmp = target.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(cp.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(target)
        return cp

    def load_checkpoint(self) -> BrowserCheckpoint | None:
        target = self.checkpoint_path
        if not target.is_file():
            return None
        data = json.loads(target.read_text(encoding="utf-8"))
        return BrowserCheckpoint.from_dict(data)

    def switch_mode(
        self,
        target_mode: BrowserState,
        reason: SwitchReason,
        *,
        step_id: str | None = None,
    ) -> BrowserCheckpoint:
        """Close & relaunch the persistent profile in target_mode at a safe step boundary."""
        if target_mode not in {BrowserState.HEADLESS, BrowserState.HEADED}:
            raise ValueError(f"target_mode must be HEADLESS or HEADED, got {target_mode!r}")
        if self._in_action:
            raise WorkletError("Refusing to switch browser mode during an active action; wait for a step boundary.")

        old_mode = self.active_mode
        checkpoint = self.save_checkpoint(target_mode=target_mode, reason=reason)
        self.backend.close()

        self.active_mode = target_mode
        self.state = target_mode
        self.backend.launch(
            headless=(target_mode == BrowserState.HEADLESS),
            profile_dir=self.profile_dir,
            storage_state=checkpoint.storage_state,
            domain_guard=self.domain_guard,
        )

        # Restore checkpoint URL (re-checked against allowlist) and verify page.
        if checkpoint.url:
            self.backend.goto(checkpoint.url)
        # Only steps explicitly marked repeat_safe may be replayed; submit/upload are NEVER auto-replayed.
        self.run_state.last_replay_step_ids = [
            sid
            for sid in checkpoint.repeat_safe_step_ids
            if sid not in checkpoint.submitted_step_ids and sid not in checkpoint.uploaded_step_ids
        ]

        reason_en = _REASON_LABELS_EN.get(reason.value, reason.value)
        reason_hi = _REASON_LABELS_HI.get(reason.value, reason.value)
        self.journal.record(
            phase="mode_change",
            action="browser_mode_switch",
            status="ok",
            reason=reason.value,
            message_en=f"Switched browser from {old_mode.value} to {target_mode.value}: {reason_en}.",
            message_hi=f"ब्राउज़र {old_mode.value} से {target_mode.value} में बदला गया: {reason_hi}।",
            step_id=step_id,
            paths=[checkpoint.url] if checkpoint.url else [],
            meta={
                "from_mode": old_mode.value,
                "to_mode": target_mode.value,
                "reason": reason.value,
                "replayed_repeat_safe_count": len(self.run_state.last_replay_step_ids),
            },
        )
        return checkpoint

    def _flush_pending_switch(self, *, step_id: str | None = None) -> None:
        if self._pending_switch is not None and not self._in_action:
            target_mode, reason = self._pending_switch
            self._pending_switch = None
            if self.active_mode != target_mode:
                self.switch_mode(target_mode, reason, step_id=step_id)

    def _pause_for_user(self, reason: SwitchReason, *, step_id: str | None = None) -> None:
        if self.active_mode != BrowserState.HEADED:
            self.switch_mode(BrowserState.HEADED, reason, step_id=step_id)
        self.state = BrowserState.WAITING_FOR_USER
        self.last_pause_reason = reason
        reason_en = _REASON_LABELS_EN.get(reason.value, reason.value)
        reason_hi = _REASON_LABELS_HI.get(reason.value, reason.value)
        self.journal.record(
            phase="mode_change",
            action="waiting_for_user",
            status="skipped",
            reason=reason.value,
            message_en=f"Paused for user action in visible browser window: {reason_en}.",
            message_hi=f"दिखने वाली ब्राउज़र विंडो में आपकी कार्रवाई की प्रतीक्षा है: {reason_hi}।",
            step_id=step_id,
            meta={"state": BrowserState.WAITING_FOR_USER.value, "reason": reason.value},
        )

    def resume_after_handover(self, *, step_id: str | None = None) -> bool:
        """Resume after login/CAPTCHA/OTP/approval. Returns to HEADLESS unless user chose Visible."""
        snap = self.backend.snapshot()
        gate = detect_human_gate(snap)
        if gate is not None:
            # Still on login/OTP/CAPTCHA/payment wall — keep waiting for user!
            self.state = BrowserState.WAITING_FOR_USER
            self.last_pause_reason = gate
            return False

        self.last_pause_reason = None
        if self.preference != BrowserPreference.VISIBLE and self.active_mode == BrowserState.HEADED:
            self.switch_mode(BrowserState.HEADLESS, SwitchReason.HANDOVER_COMPLETE, step_id=step_id)
        else:
            self.state = self.active_mode
        return True

    def record_step_outcome(self, step_id: str, *, repeat_safe: bool, advance: bool = True) -> None:
        if step_id not in self.run_state.completed_step_ids:
            self.run_state.completed_step_ids.append(step_id)
        if repeat_safe and step_id not in self.run_state.repeat_safe_step_ids:
            self.run_state.repeat_safe_step_ids.append(step_id)
        if advance:
            self.run_state.next_step_index += 1
        self._flush_pending_switch(step_id=step_id)

    def execute_goto(self, url: str, *, step_id: str, repeat_safe: bool = True) -> PageSnapshot:
        """Navigate strictly within allowed_domains and pause in HEADED mode on human gates."""
        self.domain_guard.check_url(url, step_id=step_id)
        self._in_action = True
        try:
            snap = self.backend.goto(url)
        finally:
            self._in_action = False

        self._flush_pending_switch(step_id=step_id)
        gate = detect_human_gate(snap)
        if gate is not None:
            self._pause_for_user(gate, step_id=step_id)
            raise BrowserActionPausedError(
                gate,
                f"Paused because a {_REASON_LABELS_EN[gate.value]}. Complete it in the browser window, then click Resume.",
                f"रुक गए क्योंकि {_REASON_LABELS_HI[gate.value]}। ब्राउज़र विंडो में पूरा करके Resume दबाएँ।",
            )
        self.record_step_outcome(step_id, repeat_safe=repeat_safe)
        return snap

    def execute_fill(self, selector: dict[str, str], value: str, *, step_id: str, repeat_safe: bool = True) -> PageSnapshot:
        """Fill a non-sensitive form field (passwords, OTPs, secrets always refused; values never logged)."""
        for val in selector.values():
            if isinstance(val, str) and is_password_like_field(val):
                self.journal.record(
                    phase="blocked",
                    action="browser_fill_secret_blocked",
                    status="blocked",
                    reason="Password/OTP/secret field forbidden.",
                    message_en="Blocked typing into a password/OTP/secret field. Please type it yourself.",
                    message_hi="पासवर्ड/OTP/गुप्त फ़ील्ड में टाइप करना रोक दिया गया। कृपया इसे स्वयं दर्ज करें।",
                    step_id=step_id,
                    step_type="browser_fill",
                )
                raise SecretViolationError("Worklet never fills passwords, OTPs, or secrets.")

        self._in_action = True
        try:
            snap = self._run_with_retry_and_escalate(
                step_id=step_id,
                fn=lambda: self.backend.fill(selector, value),
            )
        finally:
            self._in_action = False
        self.record_step_outcome(step_id, repeat_safe=repeat_safe)
        return snap

    def execute_upload(
        self,
        selector: dict[str, str],
        file_path: Path,
        *,
        step_id: str,
        approved: bool,
        approved_sensitive: bool = False,
        expected_receipt_text: str | None = None,
    ) -> PageSnapshot | ReceiptCheckResult:
        """Upload a sandboxed file only with approval; never auto-replays after submission/upload."""
        if self.sandbox is not None:
            resolved = self.sandbox.assert_allowed(file_path)
        else:
            resolved = Path(file_path).resolve()

        if is_sensitive_filename(resolved) and not approved_sensitive:
            self.journal.record(
                phase="blocked",
                action="browser_upload_sensitive_blocked",
                status="blocked",
                reason="Sensitive file upload blocked without explicit approval.",
                message_en=f"Blocked uploading sensitive file '{resolved.name}'.",
                message_hi=f"संवेदनशील फ़ाइल '{resolved.name}' का अपलोड रोक दिया गया।",
                step_id=step_id,
                step_type="browser_upload",
                paths=[str(resolved)],
            )
            raise SensitiveFileError(f"Blocked sensitive file upload: {resolved.name}")

        # Never replay an upload automatically if already uploaded or a receipt exists.
        if step_id in self.run_state.uploaded_step_ids:
            return self._skip_duplicate_side_effect(step_id, "browser_upload", expected_receipt_text)

        if not approved:
            self._pause_for_user(SwitchReason.FINAL_SUBMIT_REVIEW, step_id=step_id)
            raise BrowserActionPausedError(
                SwitchReason.FINAL_SUBMIT_REVIEW,
                "Upload requires explicit approval (default is No).",
                "अपलोड के लिए आपकी स्पष्ट अनुमति ज़रूरी है (डिफ़ॉल्ट: नहीं)।",
            )

        self._in_action = True
        try:
            snap = self._run_with_retry_and_escalate(
                step_id=step_id,
                fn=lambda: self.backend.upload_file(selector, resolved),
            )
        finally:
            self._in_action = False

        self.run_state.uploaded_step_ids.append(step_id)
        self.journal.record(
            phase="after",
            action="browser_upload",
            status="ok",
            reason="Approved file uploaded.",
            message_en=f"Uploaded approved file '{resolved.name}'.",
            message_hi=f"अनुमत फ़ाइल '{resolved.name}' अपलोड की गई।",
            step_id=step_id,
            step_type="browser_upload",
            paths=[str(resolved)],
            undo_op={"kind": "web_action", "irreversible": True},
        )
        self.record_step_outcome(step_id, repeat_safe=False)
        return snap

    def execute_click(
        self,
        selector: dict[str, str],
        *,
        step_id: str,
        action_kind: str = "click",
        approved: bool = False,
        expected_text: str | None = None,
        repeat_safe: bool = False,
    ) -> PageSnapshot | ReceiptCheckResult:
        """Click an element, enforcing receipt deduplication & approval on submit/send/pay/delete/upload."""
        high_risk = action_kind in {"submit", "send", "pay", "delete", "upload"}
        if high_risk:
            receipt = check_for_receipt(self.backend.snapshot(), expected_text=expected_text)
            if receipt.status == ReceiptStatus.RECEIPT_FOUND or step_id in self.run_state.submitted_step_ids:
                self.journal.record(
                    phase="skipped",
                    action="duplicate_submit_prevented",
                    status="skipped",
                    reason="Receipt already present or step already submitted; preventing second submit.",
                    message_en="Skipped submit because a receipt was already found (no second submit).",
                    message_hi="सबमिट छोड़ दिया गया क्योंकि रसीद पहले ही मिल चुकी है (दोबारा सबमिट नहीं किया गया)।",
                    step_id=step_id,
                    step_type="browser_click",
                    paths=[receipt.url] if receipt.url else [],
                )
                return receipt
            if receipt.status == ReceiptStatus.UNCLEAR:
                self._pause_for_user(SwitchReason.FINAL_SUBMIT_REVIEW, step_id=step_id)
                raise BrowserActionPausedError(
                    SwitchReason.FINAL_SUBMIT_REVIEW,
                    "Previous submission status is unclear. Please check the portal before retrying.",
                    "पिछले सबमिशन की स्थिति स्पष्ट नहीं है। कृपया दोबारा कोशिश करने से पहले पोर्टल जांचें।",
                )
            if not approved:
                self._pause_for_user(SwitchReason.FINAL_SUBMIT_REVIEW, step_id=step_id)
                raise BrowserActionPausedError(
                    SwitchReason.FINAL_SUBMIT_REVIEW,
                    f"Action '{action_kind}' requires explicit user approval (default is No).",
                    f"क्रिया '{action_kind}' के लिए स्पष्ट अनुमति ज़रूरी है (डिफ़ॉल्ट: नहीं)।",
                )

        self._in_action = True
        try:
            snap = self._run_click_with_disambiguation(selector, step_id=step_id)
        finally:
            self._in_action = False

        if high_risk:
            self.run_state.submitted_step_ids.append(step_id)
            self.journal.record(
                phase="after",
                action=f"browser_{action_kind}",
                status="ok",
                reason=f"Executed approved '{action_kind}' action.",
                message_en=f"Completed approved '{action_kind}' action on the portal (cannot be undone automatically).",
                message_hi=f"पोर्टल पर अनुमत '{action_kind}' क्रिया पूरी हुई (इसे अपने-आप वापस नहीं लिया जा सकता)।",
                step_id=step_id,
                step_type="browser_click",
                paths=[snap.url] if snap.url else [],
                undo_op={"kind": "web_action", "irreversible": True},
            )
            self.record_step_outcome(step_id, repeat_safe=False)
        else:
            self.record_step_outcome(step_id, repeat_safe=repeat_safe)
            gate = detect_human_gate(snap)
            if gate is not None:
                self._pause_for_user(gate, step_id=step_id)
                raise BrowserActionPausedError(
                    gate,
                    f"Paused because a {_REASON_LABELS_EN[gate.value]}.",
                    f"रुक गए क्योंकि {_REASON_LABELS_HI[gate.value]}।",
                )
        return snap

    def execute_download(
        self,
        selector: dict[str, str],
        dst_folder: Path,
        filename: str,
        *,
        step_id: str,
    ) -> Path:
        validate_segment_name(filename)
        if self.sandbox is not None:
            folder_real = self.sandbox.assert_allowed(dst_folder)
            dst_path = self.sandbox.assert_allowed(folder_real / filename)
            if dst_path.parent != folder_real:
                raise SandboxError(f"Download path escaped target folder: {filename!r}")
        else:
            raise SandboxError("PathSandbox is required for browser_download.")
        if dst_path.exists():
            raise SandboxError(f"Download target already exists (refusing to overwrite): {dst_path}")
        self._in_action = True
        try:
            saved = self.backend.download_file(selector, dst_path)
        finally:
            self._in_action = False
        self.record_step_outcome(step_id, repeat_safe=False)
        return saved

    def _skip_duplicate_side_effect(
        self,
        step_id: str,
        step_type: str,
        expected_text: str | None,
    ) -> ReceiptCheckResult:
        receipt = check_for_receipt(self.backend.snapshot(), expected_text=expected_text)
        self.journal.record(
            phase="skipped",
            action="duplicate_upload_prevented",
            status="skipped",
            reason="Upload already executed in this run; refusing automatic replay.",
            message_en="Skipped repeating upload automatically after restart.",
            message_hi="रीस्टार्ट के बाद अपलोड अपने-आप दोबारा नहीं किया गया।",
            step_id=step_id,
            step_type=step_type,
        )
        return receipt

    def _run_click_with_disambiguation(self, selector: dict[str, str], *, step_id: str) -> PageSnapshot:
        def _attempt() -> PageSnapshot:
            try:
                return self.backend.click(selector)
            except AmbiguousElementError as exc:
                if self.model_adapter is None:
                    raise
                picked = choose_candidate_with_model(
                    self.model_adapter,
                    goal_description=f"Click element matching {selector}",
                    candidates=exc.candidates,
                )
                if picked is None:
                    raise
                self.journal.record(
                    phase="info",
                    action="candidate_picked_by_model",
                    status="ok",
                    reason="Model picked one code-supplied candidate index.",
                    message_en=f"Disambiguated element using candidate #{picked.index} ({picked.role}).",
                    message_hi=f"कोड द्वारा दिए गए विकल्प #{picked.index} ({picked.role}) का चयन किया गया।",
                    step_id=step_id,
                    step_type="browser_click",
                    meta={"candidate_index": picked.index, "role": picked.role},
                )
                return self.backend.click(selector, candidate_index=picked.index)

        return self._run_with_retry_and_escalate(step_id=step_id, fn=_attempt)

    def _run_with_retry_and_escalate(self, *, step_id: str, fn: Any) -> PageSnapshot:
        try:
            snap = fn()
            self.run_state.failure_counts[step_id] = 0
            return snap
        except (ElementNotFoundError, AmbiguousElementError):
            count = self.run_state.failure_counts.get(step_id, 0) + 1
            self.run_state.failure_counts[step_id] = count
            if count >= 2:
                # End action guard temporarily so step-boundary switch can run cleanly.
                self._in_action = False
                self._pause_for_user(SwitchReason.ELEMENT_FAILED_TWICE, step_id=step_id)
                raise BrowserActionPausedError(
                    SwitchReason.ELEMENT_FAILED_TWICE,
                    f"Element lookup failed twice on step '{step_id}'. Switched to visible browser for handover.",
                    f"चरण '{step_id}' पर तत्व दो बार नहीं मिला। मदद के लिए ब्राउज़र विंडो खोली गई है।",
                )
            raise
