"""Validate both bundled templates thoroughly."""

from __future__ import annotations

from worklet.catalogue import compute_risk_summary
from worklet.planner import describe_workflow_plain
from worklet.templates import get_template, list_templates


def test_submission_assistant_template_valid_and_safe() -> None:
    wf = get_template("submission_assistant")
    assert wf["allowed_domains"] == ["127.0.0.1:8099"]
    assert wf["metadata"]["source"] == "template"

    by_id = {s["id"]: s for s in wf["steps"]}
    assert by_id["upload_bundle"]["requires_approval"] is True
    assert by_id["upload_bundle"]["repeat_safe"] is False
    assert by_id["click_submit"]["requires_approval"] is True
    assert by_id["click_submit"]["repeat_safe"] is False
    assert by_id["approve_submit"]["params"]["default"] is False
    assert by_id["fill_roll_number"]["type"] == "browser_fill"

    summary = compute_risk_summary(wf)
    assert summary["max_risk"] == "high"
    assert summary["uses_browser"] is True
    assert summary["uses_model"] is False
    assert "Submission Assistant" in describe_workflow_plain(wf, language="en")
    assert "अनुमतियाँ" in describe_workflow_plain(wf, language="hi")


def test_study_folder_organizer_template_valid_and_safe() -> None:
    wf = get_template("study_folder_organizer")
    assert wf["allowed_domains"] == []
    by_id = {s["id"]: s for s in wf["steps"]}
    assert by_id["classify_docs"]["type"] == "classify"
    assert by_id["approve_moves"]["params"]["default"] is False
    assert by_id["move_files"]["requires_approval"] is True

    summary = compute_risk_summary(wf)
    assert summary["max_risk"] == "medium"
    assert summary["uses_model"] is True
    assert summary["uses_browser"] is False


def test_list_templates_returns_four_templates() -> None:
    tpls = list_templates()
    assert len(tpls) == 4
    assert {t["id"] for t in tpls} == {
        "submission_assistant",
        "study_folder_organizer",
        "organizer_to_submission",
        "notes_to_flashcards",
    }
    by_id = {t["id"]: t for t in tpls}
    assert by_id["organizer_to_submission"]["category"] == "chained"
    assert by_id["organizer_to_submission"]["permissions"]["chain_workflows"] == [
        "study_folder_organizer",
        "submission_assistant",
    ]
