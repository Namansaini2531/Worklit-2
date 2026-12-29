"""Tests for workflow planner, single repair attempt, broken JSON handling, Hindi, and chat edits."""

from __future__ import annotations

import copy
import json

import pytest

from worklit.model_adapter import FakeModelAdapter
from worklit.models import ModelOfflineError, ModelResponseError
from worklit.planner import draft_workflow, edit_workflow_with_model


def _valid_draft(lang: str = "en") -> dict:
    return {
        "schema_version": "1.0",
        "id": "lab_helper",
        "name": "लैब सहायक" if lang == "hi" else "Lab Helper",
        "version": "1.0.0",
        "description": "लैब फ़ाइलें इकट्ठी करें" if lang == "hi" else "Collect and zip lab files.",
        "language": lang,
        "roles": {
            "lab_folder": {"description": "Lab files", "kind": "folder", "required": True},
            "output_folder": {"description": "Outputs", "kind": "folder", "required": True},
        },
        "allowed_domains": [],
        "steps": [
            {
                "id": "scan_1",
                "type": "scan_folder",
                "params": {"folder": "{lab_folder}", "recursive": True},
                "inputs": ["{lab_folder}"],
                "outputs": ["files"],
            },
            {
                "id": "zip_1",
                "type": "zip",
                "params": {"src_folder": "{lab_folder}", "dst_zip": "{output_folder}/lab.zip"},
                "inputs": ["step:scan_1.files"],
                "outputs": ["bundle"],
            },
        ],
    }


def test_draft_workflow_happy_path_and_hindi_prompt_and_output() -> None:
    fake = FakeModelAdapter(responses=[f"```json\n{json.dumps(_valid_draft('hi'), ensure_ascii=False)}\n```"])
    result = draft_workflow(fake, "मेरी लैब फ़ाइलें स्कैन करके ज़िप बनाओ", language="hi")

    assert result.repaired is False
    assert result.attempts == 1
    assert result.workflow["permissions"]["read_roles"] == ["lab_folder"]
    assert result.workflow["permissions"]["write_roles"] == ["output_folder"]
    assert "Steps:" in result.plan_en
    assert "चरण:" in result.plan_hi
    # Prompt must carry the catalogue, schema, and untrusted-data policy.
    sent_system = fake.calls[0][0]["content"]
    sent_user = fake.calls[0][1]["content"]
    assert "UNTRUSTED DATA" in sent_system
    assert "STEP CATALOGUE" in sent_user
    assert "PLANNER DRAFT JSON SCHEMA" in sent_user
    assert "Hindi (hi)" in sent_user


def test_broken_json_repaired_in_one_attempt() -> None:
    fake = FakeModelAdapter(responses=["{not valid json", json.dumps(_valid_draft())])
    result = draft_workflow(fake, "Zip my lab folder")

    assert result.repaired is True
    assert result.attempts == 2
    assert len(fake.calls) == 2
    assert "failed Worklit validation" in fake.calls[1][-1]["content"]


def test_unknown_step_triggers_repair_and_recovers() -> None:
    bad = _valid_draft()
    bad["steps"].append({"id": "shell_1", "type": "run_shell", "params": {}, "inputs": [], "outputs": []})
    fake = FakeModelAdapter(responses=[json.dumps(bad), json.dumps(_valid_draft())])
    result = draft_workflow(fake, "Zip my lab folder")

    assert result.repaired is True
    assert "run_shell" in fake.calls[1][-1]["content"]
    assert all(s["type"] != "run_shell" for s in result.workflow["steps"])


def test_broken_json_twice_stops_after_one_repair_attempt() -> None:
    fake = FakeModelAdapter(
        responses=[
            "totally broken 1",
            "totally broken 2",
            json.dumps(_valid_draft()),  # Must NEVER be reached!
        ]
    )
    with pytest.raises(ModelResponseError) as exc_info:
        draft_workflow(fake, "Zip my lab folder")

    assert len(fake.calls) == 2
    assert "1 repair attempt" in exc_info.value.message_en
    assert "एक सुधार प्रयास" in exc_info.value.message_hi


def test_model_offline_raises_clear_bilingual_message() -> None:
    fake = FakeModelAdapter(
        responses=[
            ModelOfflineError(
                message_en="Could not reach Ollama. Use a ready template.",
                message_hi="Ollama से संपर्क नहीं हो पाया। तैयार टेम्पलेट इस्तेमाल करें।",
            )
        ]
    )
    with pytest.raises(ModelOfflineError) as exc_info:
        draft_workflow(fake, "Organize notes")
    assert "template" in exc_info.value.message_en.lower()
    assert "टेम्पलेट" in exc_info.value.message_hi


def test_chat_edit_bumps_minor_version_and_highlights_new_permissions() -> None:
    initial_wf = draft_workflow(FakeModelAdapter(responses=[json.dumps(_valid_draft())]), "Zip lab").workflow

    edited_draft = copy.deepcopy(_valid_draft())
    edited_draft["id"] = "model_tried_to_rename_id"
    edited_draft["allowed_domains"] = ["127.0.0.1:8099"]
    edited_draft["steps"].extend(
        [
            {
                "id": "goto_1",
                "type": "browser_goto",
                "params": {"url": "http://127.0.0.1:8099/login"},
                "inputs": [],
                "outputs": ["page"],
            },
            {
                "id": "upload_1",
                "type": "browser_upload",
                "params": {"selector": {"label": "ZIP"}, "file": "{output_folder}/lab.zip"},
                "inputs": ["step:zip_1.bundle"],
                "outputs": ["uploaded"],
            },
        ]
    )

    edit_res = edit_workflow_with_model(
        FakeModelAdapter(responses=[json.dumps(edited_draft)]),
        initial_wf,
        "Also upload lab.zip to 127.0.0.1:8099",
    )

    # Original workflow ID preserved; minor version bumped due to new permissions.
    assert edit_res.workflow["id"] == "lab_helper"
    assert edit_res.workflow["version"] == "1.1.0"
    assert edit_res.diff["added_steps"] == ["goto_1", "upload_1"]
    assert edit_res.diff["added_domains"] == ["127.0.0.1:8099"]
    assert edit_res.diff["permissions"]["has_new_permissions"] is True
    assert edit_res.diff["permissions"]["added"]["network_domains"] == ["127.0.0.1:8099"]
    assert edit_res.diff["permissions"]["added"]["external_actions"] == ["upload"]
