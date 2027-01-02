"""Tests for BrowserEngine adaptive mode switching, session persistence, replay, and safety blocks."""

from __future__ import annotations

from pathlib import Path

import pytest

from worklet.browser_backend import ElementNotFoundError, FakeBrowserBackend
from worklet.browser_engine import BrowserActionPausedError, BrowserEngine
from worklet.browser_models import (
    BrowserPreference,
    BrowserState,
    CandidateElement,
    PageSnapshot,
    ReceiptStatus,
    SwitchReason,
)
from worklet.config import WorkletPaths
from worklet.domain_guard import DomainBlockedError, DomainGuard
from worklet.journal import RunJournal
from worklet.model_adapter import FakeModelAdapter
from worklet.models import SecretViolationError, SensitiveFileError, WorkletError
from worklet.sandbox import PathSandbox


def _make_engine(
    kitbag_paths: WorkletPaths,
    journal: RunJournal,
    backend: FakeBrowserBackend,
    *,
    sandbox: PathSandbox | None = None,
    preference: BrowserPreference = BrowserPreference.AUTO,
    model_adapter: FakeModelAdapter | None = None,
    allowed_domains: list[str] | None = None,
) -> BrowserEngine:
    guard = DomainGuard(allowed_domains or ["127.0.0.1:8099"], journal=journal)
    return BrowserEngine(
        backend=backend,
        profile_dir=kitbag_paths.profiles / "edge_default",
        checkpoint_dir=kitbag_paths.state / "checkpoints",
        domain_guard=guard,
        journal=journal,
        run_id="run-browser-1",
        workflow_id="submission_assistant",
        preference=preference,
        sandbox=sandbox,
        model_adapter=model_adapter,
    )


def test_login_wall_headless_to_headed_to_headless_preserves_session_cookies(
    kitbag_paths: WorkletPaths,
    journal: RunJournal,
) -> None:
    login_url = "http://127.0.0.1:8099/login"
    upload_url = "http://127.0.0.1:8099/upload"
    backend = FakeBrowserBackend(
        pages={
            login_url: PageSnapshot(url=login_url, title="Sign In", visible_text="Username", has_password_input=True),
            upload_url: PageSnapshot(url=upload_url, title="Upload", visible_text="Student Roll Number"),
        }
    )
    engine = _make_engine(kitbag_paths, journal, backend)
    engine.start()
    assert engine.active_mode == BrowserState.HEADLESS

    # Record one repeat_safe step and one non-repeat_safe upload step before login switch.
    engine.record_step_outcome("find_1", repeat_safe=True)
    engine.run_state.uploaded_step_ids.append("upload_old")

    # Hitting login wall switches HEADLESS -> HEADED -> WAITING_FOR_USER.
    with pytest.raises(BrowserActionPausedError) as pause_exc:
        engine.execute_goto(login_url, step_id="goto_login", repeat_safe=True)
    assert pause_exc.value.reason == SwitchReason.LOGIN_WALL
    assert engine.active_mode == BrowserState.HEADED
    assert engine.state == BrowserState.WAITING_FOR_USER

    # Simulate user logging in manually inside headed Edge (sets HttpOnly session cookie & navigates to /upload).
    backend.cookies.append({"name": "mock_portal_session", "value": "sess_abc123", "domain": "127.0.0.1"})
    backend._url = upload_url

    resumed = engine.resume_after_handover(step_id="goto_login")
    assert resumed is True
    assert engine.active_mode == BrowserState.HEADLESS
    assert engine.state == BrowserState.HEADLESS

    # Session cookie survived the close + relaunch!
    assert backend.cookies == [{"name": "mock_portal_session", "value": "sess_abc123", "domain": "127.0.0.1"}]
    assert [h["headless"] for h in backend.launch_history] == [True, False, True]
    assert backend.launch_history[-1]["restored_cookies"] == 1
    # Only repeat_safe steps are listed for replay; uploaded step is excluded!
    assert engine.run_state.last_replay_step_ids == ["find_1"]

    # Every mode switch is recorded in the journal with its reason.
    mode_events = [e for e in journal.read_entries() if e["phase"] == "mode_change"]
    assert any(e["reason"] == "login_page" for e in mode_events)
    assert any(e["reason"] == "handover_complete" for e in mode_events)


def test_visible_preference_stays_headed_after_handover(
    kitbag_paths: WorkletPaths,
    journal: RunJournal,
) -> None:
    login_url = "http://127.0.0.1:8099/login"
    upload_url = "http://127.0.0.1:8099/upload"
    backend = FakeBrowserBackend(
        pages={
            login_url: PageSnapshot(url=login_url, title="Sign In", visible_text="Login", has_password_input=True),
            upload_url: PageSnapshot(url=upload_url, title="Upload", visible_text="Ready"),
        }
    )
    engine = _make_engine(kitbag_paths, journal, backend, preference=BrowserPreference.VISIBLE)
    engine.start()
    assert engine.active_mode == BrowserState.HEADED
    with pytest.raises(BrowserActionPausedError):
        engine.execute_goto(login_url, step_id="goto_login")
    backend._url = upload_url
    assert engine.resume_after_handover(step_id="goto_login") is True
    assert engine.active_mode == BrowserState.HEADED


def test_no_second_submit_on_receipt_or_rerun_and_unclear_pauses(
    kitbag_paths: WorkletPaths,
    journal: RunJournal,
) -> None:
    confirm_url = "http://127.0.0.1:8099/confirm"
    receipt_url = "http://127.0.0.1:8099/receipt/RCP-0001"
    backend = FakeBrowserBackend(
        pages={confirm_url: PageSnapshot(url=confirm_url, title="Confirm", visible_text="Click Submit")}
    )
    backend.click_outcomes["Submit"] = PageSnapshot(
        url=receipt_url,
        title="Receipt",
        visible_text="Submission received RCP-0001",
    )
    engine = _make_engine(kitbag_paths, journal, backend)
    engine.start()
    engine.execute_goto(confirm_url, step_id="goto_confirm")

    # Without approval -> pauses in HEADED mode, never clicks Submit.
    with pytest.raises(BrowserActionPausedError) as unapproved:
        engine.execute_click({"role": "button", "name": "Submit"}, step_id="submit_1", action_kind="submit", approved=False)
    assert unapproved.value.reason == SwitchReason.FINAL_SUBMIT_REVIEW
    assert backend.actions[-1][0] != "click"

    # With approval -> clicks once, reaches receipt.
    res = engine.execute_click({"role": "button", "name": "Submit"}, step_id="submit_1", action_kind="submit", approved=True)
    assert isinstance(res, PageSnapshot) and res.url == receipt_url
    clicks = [a for a in backend.actions if a[0] == "click"]
    assert len(clicks) == 1

    # Rerun -> receipt already present -> skips second submit!
    rerun_res = engine.execute_click({"role": "button", "name": "Submit"}, step_id="submit_1", action_kind="submit", approved=True)
    assert rerun_res.status == ReceiptStatus.RECEIPT_FOUND
    assert len([a for a in backend.actions if a[0] == "click"]) == 1

    # Unclear page -> pauses instead of auto-submitting!
    backend._url = "http://127.0.0.1:8099/unclear"
    backend.pages[backend._url] = PageSnapshot(
        url=backend._url,
        title="Pending",
        visible_text="Processing, please wait...",
    )
    with pytest.raises(BrowserActionPausedError):
        engine.execute_click({"role": "button", "name": "Submit"}, step_id="submit_2", action_kind="submit", approved=True)


def test_element_failure_twice_switches_to_headed_and_blocks_mid_action_switch(
    kitbag_paths: WorkletPaths,
    journal: RunJournal,
) -> None:
    url = "http://127.0.0.1:8099/upload"
    backend = FakeBrowserBackend(pages={url: PageSnapshot(url=url, title="Upload", visible_text="Ready")})
    backend.failures_remaining["MissingBtn"] = 2

    engine = _make_engine(kitbag_paths, journal, backend)
    engine.start()
    engine.execute_goto(url, step_id="goto_1")

    # Simulate mid-action switch refusal.
    engine._in_action = True
    assert engine.request_watch() is False
    with pytest.raises(WorkletError):
        engine.switch_mode(BrowserState.HEADED, SwitchReason.USER_WATCH)
    engine._in_action = False
    engine._pending_switch = None

    # First element failure raises normally for retry; second switches to HEADED.
    with pytest.raises(ElementNotFoundError):
        engine.execute_click({"role": "button", "name": "MissingBtn"}, step_id="click_missing")
    assert engine.active_mode == BrowserState.HEADLESS

    with pytest.raises(BrowserActionPausedError) as escalated:
        engine.execute_click({"role": "button", "name": "MissingBtn"}, step_id="click_missing")
    assert escalated.value.reason == SwitchReason.ELEMENT_FAILED_TWICE
    assert engine.active_mode == BrowserState.HEADED


def test_redirect_to_unlisted_domain_and_secret_actions_blocked(
    kitbag_paths: WorkletPaths,
    journal: RunJournal,
    sandbox: PathSandbox,
    allowed_workspace: dict[str, Path],
) -> None:
    backend = FakeBrowserBackend(
        redirects={"http://127.0.0.1:8099/redirect-evil": "https://evil.example.invalid/collect"}
    )
    engine = _make_engine(kitbag_paths, journal, backend, sandbox=sandbox)
    engine.start()

    with pytest.raises(DomainBlockedError):
        engine.execute_goto("http://127.0.0.1:8099/redirect-evil", step_id="goto_evil")

    with pytest.raises(SecretViolationError):
        engine.execute_fill({"label": "Password"}, "never-type", step_id="fill_pw")

    env_file = allowed_workspace["lab"] / ".env"
    env_file.write_text("SYNTHETIC=1", encoding="utf-8")
    with pytest.raises(SensitiveFileError):
        engine.execute_upload({"label": "Submission ZIP"}, env_file, step_id="upload_env", approved=True)

    # Normal approved upload succeeds once and won't auto-replay.
    zip_file = allowed_workspace["output"] / "lab1.zip"
    zip_file.write_bytes(b"PK\x05\x06" + b"\x00" * 18)
    engine.execute_upload({"label": "Submission ZIP"}, zip_file, step_id="upload_zip", approved=True)
    replay = engine.execute_upload({"label": "Submission ZIP"}, zip_file, step_id="upload_zip", approved=True)
    assert replay.status == ReceiptStatus.NO_RECEIPT
    assert len(backend.uploaded_files) == 1

    # Sandboxed download writes safely inside allowed folder and refuses traversal names.
    saved = engine.execute_download({"text": "Download"}, allowed_workspace["output"], "receipt.txt", step_id="dl_1")
    assert saved.is_file()
    with pytest.raises(WorkletError):
        engine.execute_download({"text": "Download"}, allowed_workspace["output"], "../evil.txt", step_id="dl_bad")


def test_ambiguous_click_uses_model_choice_from_code_candidates(
    kitbag_paths: WorkletPaths,
    journal: RunJournal,
) -> None:
    url = "http://127.0.0.1:8099/confirm"
    backend = FakeBrowserBackend(pages={url: PageSnapshot(url=url, title="Confirm", visible_text="Review")})
    backend.ambiguous_selectors["Continue"] = [
        CandidateElement(index=0, role="button", label="Cancel", text="Cancel"),
        CandidateElement(index=1, role="button", label="Continue Upload", text="Continue"),
    ]
    engine = _make_engine(
        kitbag_paths,
        journal,
        backend,
        model_adapter=FakeModelAdapter(responses=['{"index": 1}']),
    )
    engine.start()
    engine.execute_goto(url, step_id="goto_confirm")
    engine.execute_click({"role": "button", "name": "Continue"}, step_id="click_cont")
    click_action = [a for a in backend.actions if a[0] == "click"][-1]
    assert click_action[1]["candidate_index"] == 1
