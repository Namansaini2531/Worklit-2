"""Tests for human-gate detection, receipt detection, and safe model candidate picking."""

from __future__ import annotations

import pytest

from worklet.browser_models import CandidateElement, PageSnapshot, ReceiptStatus, SwitchReason
from worklet.model_adapter import FakeModelAdapter
from worklet.page_inspector import (
    check_for_receipt,
    choose_candidate_with_model,
    detect_human_gate,
)


@pytest.mark.parametrize(
    ("snapshot", "expected"),
    [
        (PageSnapshot(url="http://127.0.0.1:8099/login", title="Sign In", visible_text="Username", has_password_input=True), SwitchReason.LOGIN_WALL),
        (PageSnapshot(url="http://127.0.0.1:8099/otp", title="2FA", visible_text="Enter OTP code", has_otp_input=True), SwitchReason.OTP_REQUIRED),
        (PageSnapshot(url="http://127.0.0.1:8099/check", title="Check", visible_text="Verify you are human", has_captcha_marker=True), SwitchReason.CAPTCHA_DETECTED),
        (PageSnapshot(url="http://127.0.0.1:8099/pay", title="Fee", visible_text="Card Number", has_payment_marker=True), SwitchReason.PAYMENT_PAGE),
        (PageSnapshot(url="http://127.0.0.1:8099/upload", title="Upload", visible_text="Choose zip file"), None),
    ],
)
def test_detect_human_gate(snapshot: PageSnapshot, expected: SwitchReason | None) -> None:
    assert detect_human_gate(snapshot) == expected


def test_check_for_receipt_states() -> None:
    found = check_for_receipt(
        PageSnapshot(url="http://127.0.0.1:8099/receipt/RCP-1234", title="Receipt", visible_text="Submission received")
    )
    assert found.status == ReceiptStatus.RECEIPT_FOUND

    unclear = check_for_receipt(
        PageSnapshot(url="http://127.0.0.1:8099/confirm", title="Confirm", visible_text="Processing, please wait...")
    )
    assert unclear.status == ReceiptStatus.UNCLEAR

    none = check_for_receipt(
        PageSnapshot(url="http://127.0.0.1:8099/confirm", title="Confirm", visible_text="Review upload and click Submit")
    )
    assert none.status == ReceiptStatus.NO_RECEIPT


def test_choose_candidate_with_model_validates_strictly() -> None:
    candidates = [
        CandidateElement(index=0, role="button", label="Cancel", text="Cancel"),
        CandidateElement(index=1, role="button", label="Submit Lab", text="Submit"),
        CandidateElement(index=2, role="button", label="Disabled", text="Submit", disabled=True),
    ]

    valid = choose_candidate_with_model(
        FakeModelAdapter(responses=['{"index": 1}']),
        goal_description="Submit assignment",
        candidates=candidates,
    )
    assert valid is not None and valid.index == 1

    # Out-of-bounds index, disabled index, boolean masquerading as int, and raw script all rejected.
    for bad in ('{"index": 99}', '{"index": 2}', '{"index": true}', '{"selector": "button"}', "not json"):
        picked = choose_candidate_with_model(
            FakeModelAdapter(responses=[bad]),
            goal_description="Submit assignment",
            candidates=candidates,
        )
        assert picked is None
