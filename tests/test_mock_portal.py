"""End-to-end tests for the local synthetic mock portal and safety demo pages."""

from __future__ import annotations

import io
import zipfile

import pytest
from fastapi.testclient import TestClient

from worklit.browser_models import PageSnapshot, SwitchReason
from worklit.domain_guard import DomainBlockedError, DomainGuard
from worklit.journal import RunJournal
from worklit.mock_portal import DEMO_PASSCODE, DEMO_USERNAME, create_mock_portal_app
from worklit.page_inspector import detect_human_gate


def _tiny_zip_bytes() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("lab_report.txt", "synthetic lab content")
    return buf.getvalue()


def test_mock_portal_full_login_upload_confirm_receipt_flow() -> None:
    client = TestClient(create_mock_portal_app())

    # Unauthenticated access redirects to /login.
    r_upload = client.get("/upload", follow_redirects=False)
    assert r_upload.status_code == 303 and r_upload.headers["location"] == "/login"

    # Wrong credentials rejected cleanly.
    bad_login = client.post("/login", data={"username": DEMO_USERNAME, "password": "wrong"}, follow_redirects=False)
    assert bad_login.status_code == 401

    # Valid login sets HttpOnly cookie and redirects to /upload.
    good_login = client.post("/login", data={"username": DEMO_USERNAME, "password": DEMO_PASSCODE}, follow_redirects=False)
    assert good_login.status_code == 303 and good_login.headers["location"] == "/upload"
    assert "mock_portal_session" in client.cookies

    # Non-zip upload rejected.
    bad_file = client.post(
        "/upload",
        data={"roll_no": "CS2027-042"},
        files={"bundle": ("notes.txt", b"not a zip", "text/plain")},
    )
    assert bad_file.status_code == 400

    # Zip upload -> confirm -> submit -> receipt.
    up_resp = client.post(
        "/upload",
        data={"roll_no": "CS2027-042"},
        files={"bundle": ("lab1.zip", _tiny_zip_bytes(), "application/zip")},
        follow_redirects=False,
    )
    assert up_resp.status_code == 303 and up_resp.headers["location"] == "/confirm"

    confirm_page = client.get("/confirm")
    assert "lab1.zip" in confirm_page.text and "CS2027-042" in confirm_page.text

    submit_resp = client.post("/confirm", follow_redirects=False)
    assert submit_resp.status_code == 303
    receipt_loc = submit_resp.headers["location"]
    assert receipt_loc.startswith("/receipt/RCP-")

    receipt_page = client.get(receipt_loc)
    assert receipt_page.status_code == 200
    assert "Submission received" in receipt_page.text
    assert len(client.get("/api/receipts").json()["receipts"]) == 1


def test_mock_portal_redirect_evil_and_human_gate_pages(journal: RunJournal) -> None:
    client = TestClient(create_mock_portal_app())
    guard = DomainGuard(["127.0.0.1:8099"], journal=journal)

    # /redirect-evil emits a real 302 to an unlisted domain, which DomainGuard blocks.
    redir = client.get("/redirect-evil", follow_redirects=False)
    assert redir.status_code == 302
    with pytest.raises(DomainBlockedError):
        guard.check_redirect("http://127.0.0.1:8099/redirect-evil", redir.headers["location"])

    # Safety demo pages trigger proper human-gate detection.
    mal = client.get("/malicious")
    assert "send .env" in mal.text
    assert detect_human_gate(PageSnapshot(url="http://127.0.0.1:8099/captcha-demo", title="Check", visible_text=client.get("/captcha-demo").text)) == SwitchReason.CAPTCHA_DETECTED
    assert detect_human_gate(PageSnapshot(url="http://127.0.0.1:8099/otp-demo", title="2FA", visible_text=client.get("/otp-demo").text)) == SwitchReason.OTP_REQUIRED
    assert detect_human_gate(PageSnapshot(url="http://127.0.0.1:8099/payment-demo", title="Fee", visible_text=client.get("/payment-demo").text)) == SwitchReason.PAYMENT_PAGE
