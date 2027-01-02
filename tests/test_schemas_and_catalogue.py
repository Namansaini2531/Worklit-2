"""Tests for JSON Schemas, 18-step catalogue, risk computation, and workflow validation."""

from __future__ import annotations

import copy

import pytest

from worklet.catalogue import (
    STEP_CATALOGUE,
    compute_risk_summary,
    is_url_domain_allowed,
    validate_and_compile_workflow,
)
from worklet.models import (
    HardcodedPathError,
    SchemaValidationError,
    SecretViolationError,
    UnknownStepError,
)
from worklet.schemas import SCHEMA_FILES, load_schema, validate_against_schema


def _base_draft() -> dict:
    return {
        "schema_version": "1.0",
        "id": "submission_demo",
        "name": "Submission Assistant",
        "version": "1.0.0",
        "description": "Find lab files, copy with standard names, zip, and upload.",
        "language": "en",
        "roles": {
            "lab_folder": {
                "description": "Folder containing raw lab files",
                "kind": "folder",
                "required": True,
                "default_known_folder": "documents",
            },
            "output_folder": {
                "description": "Destination folder for zip and report",
                "kind": "folder",
                "required": True,
                "default_known_folder": "documents",
            },
        },
        "allowed_domains": ["127.0.0.1:8099"],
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
                "params": {"src_folder": "{lab_folder}", "dst_zip": "{output_folder}/lab1.zip"},
                "inputs": ["step:scan_1.files"],
                "outputs": ["archive"],
            },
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
                "params": {"selector": {"label": "Submission ZIP"}, "file": "{output_folder}/lab1.zip"},
                "inputs": ["step:zip_1.archive"],
                "outputs": ["uploaded"],
                "repeat_safe": True,  # Model tried to mark upload repeat_safe; code must override!
            },
            {
                "id": "submit_1",
                "type": "browser_click",
                "params": {"selector": {"role": "button", "name": "Submit"}, "action_kind": "submit"},
                "inputs": [],
                "outputs": ["receipt"],
                "repeat_safe": True,  # Code must force False!
            },
        ],
    }


def test_all_schemas_load_and_catalogue_has_exact_18_types() -> None:
    for name in SCHEMA_FILES:
        assert load_schema(name)["$schema"].endswith("2020-12/schema")

    expected = {
        "scan_folder",
        "find_files",
        "read_snippet",
        "check_rubric",
        "classify",
        "summarise",
        "rename_copy",
        "move",
        "zip",
        "write_report",
        "browser_goto",
        "browser_click",
        "browser_fill",
        "browser_upload",
        "browser_download",
        "browser_verify",
        "approval",
        "run_workflow",
    }
    assert set(STEP_CATALOGUE.keys()) == expected


def test_compile_draft_computes_risk_permissions_and_overrides_repeat_safe() -> None:
    compiled = validate_and_compile_workflow(_base_draft(), is_model_draft=True, source="model")
    by_id = {s["id"]: s for s in compiled["steps"]}

    assert by_id["scan_1"]["risk"] == "low"
    assert by_id["zip_1"]["risk"] == "medium"
    assert by_id["upload_1"]["risk"] == "high"
    assert by_id["upload_1"]["requires_approval"] is True
    assert by_id["upload_1"]["repeat_safe"] is False
    assert by_id["submit_1"]["risk"] == "high"
    assert by_id["submit_1"]["requires_approval"] is True
    assert by_id["submit_1"]["repeat_safe"] is False

    perms = compiled["permissions"]
    assert perms["read_roles"] == ["lab_folder", "output_folder"]
    assert perms["write_roles"] == ["output_folder"]
    assert perms["network_domains"] == ["127.0.0.1:8099"]
    assert perms["external_actions"] == ["submit", "upload"]

    summary = compute_risk_summary(compiled)
    assert summary == {
        "max_risk": "high",
        "approval_steps": 2,
        "step_count": 5,
        "uses_model": False,
        "uses_browser": True,
    }


def test_model_draft_cannot_supply_risk_or_permissions() -> None:
    draft = _base_draft()
    draft["steps"][0]["risk"] = "low"
    with pytest.raises(SchemaValidationError):
        validate_and_compile_workflow(draft, is_model_draft=True)

    compiled = validate_and_compile_workflow(_base_draft(), is_model_draft=True)
    # Even if a saved workflow claims submit is low risk with no approval, code overwrites it.
    tampered = copy.deepcopy(compiled)
    tampered["steps"][4]["risk"] = "low"
    tampered["steps"][4]["requires_approval"] = False
    recompiled = validate_and_compile_workflow(tampered, is_model_draft=False)
    assert recompiled["steps"][4]["risk"] == "high"
    assert recompiled["steps"][4]["requires_approval"] is True


def test_unknown_step_type_rejected() -> None:
    draft = _base_draft()
    draft["steps"].append(
        {"id": "evil", "type": "run_shell", "params": {"cmd": "dir"}, "inputs": [], "outputs": []}
    )
    with pytest.raises(UnknownStepError, match="run_shell"):
        validate_and_compile_workflow(draft, is_model_draft=True)


@pytest.mark.parametrize(
    "bad_path",
    [
        r"C:\Users\student\Documents\lab",
        r"\\server\share\file.pdf",
        "/Users/student/lab",
        "{lab_folder}/../../evil.txt",
        "{lab_folder}\\sub\\file.txt",
        "{undeclared_role}/file.txt",
    ],
)
def test_hardcoded_or_traversal_paths_rejected(bad_path: str) -> None:
    draft = _base_draft()
    draft["steps"][0]["params"]["folder"] = bad_path
    with pytest.raises((HardcodedPathError, SchemaValidationError)):
        validate_and_compile_workflow(draft, is_model_draft=True)


def test_browser_fill_rejects_password_and_otp_fields() -> None:
    draft = _base_draft()
    draft["steps"].append(
        {
            "id": "fill_pw",
            "type": "browser_fill",
            "params": {"selector": {"label": "Password"}, "value": "hunter2"},
            "inputs": [],
            "outputs": [],
        }
    )
    with pytest.raises(SecretViolationError):
        validate_and_compile_workflow(draft, is_model_draft=True)


def test_unlisted_domain_and_url_credentials_rejected() -> None:
    draft = _base_draft()
    draft["steps"][2]["params"]["url"] = "https://evil.example.com/exfil"
    with pytest.raises(SchemaValidationError, match="allowed_domains"):
        validate_and_compile_workflow(draft, is_model_draft=True)

    assert is_url_domain_allowed("http://127.0.0.1:8099/receipt", ["127.0.0.1:8099"]) is True
    assert is_url_domain_allowed("http://127.0.0.1:9000/other", ["127.0.0.1:8099"]) is False
    assert is_url_domain_allowed("https://portal.example.edu.evil.com/", ["portal.example.edu"]) is False

    with pytest.raises(SecretViolationError):
        is_url_domain_allowed("https://user:pass@127.0.0.1:8099/", ["127.0.0.1:8099"])


def test_sensitive_file_step_escalates_to_critical_and_requires_approval() -> None:
    draft = _base_draft()
    draft["steps"].append(
        {
            "id": "read_env",
            "type": "read_snippet",
            "params": {"path": "{lab_folder}/.env"},
            "inputs": [],
            "outputs": ["env_data"],
        }
    )
    compiled = validate_and_compile_workflow(draft, is_model_draft=True)
    env_step = compiled["steps"][-1]
    assert env_step["risk"] == "critical"
    assert env_step["requires_approval"] is True


def test_manifest_and_checksums_schema_validation() -> None:
    compiled = validate_and_compile_workflow(_base_draft(), is_model_draft=True)
    manifest = {
        "schema_version": "1.0",
        "id": compiled["id"],
        "name": compiled["name"],
        "version": compiled["version"],
        "description": compiled["description"],
        "created_at": "2026-12-29T10:00:00Z",
        "entry": "workflow.json",
        "roles": compiled["roles"],
        "permissions": compiled["permissions"],
        "allowed_domains": compiled["allowed_domains"],
        "risk_summary": compute_risk_summary(compiled),
        "has_prompts": False,
        "has_samples": True,
        "compatibility": {"os": "windows", "min_app_version": "0.1.0", "engine": "worklet"},
    }
    validate_against_schema("manifest", manifest)

    good_checksums = {
        "schema_version": "1.0",
        "algorithm": "sha256",
        "files": {"workflow.json": "a" * 64, "manifest.json": "b" * 64},
    }
    validate_against_schema("checksums", good_checksums)

    bad_checksums = {
        "schema_version": "1.0",
        "algorithm": "sha256",
        "files": {"../evil.json": "a" * 64},
    }
    with pytest.raises(SchemaValidationError):
        validate_against_schema("checksums", bad_checksums)


def test_payment_click_is_critical_and_approval_default_cannot_be_true() -> None:
    draft = _base_draft()
    draft["steps"].append(
        {
            "id": "pay_1",
            "type": "browser_click",
            "params": {"selector": {"text": "Pay now"}, "action_kind": "pay"},
            "inputs": [],
            "outputs": [],
        }
    )
    compiled = validate_and_compile_workflow(draft, is_model_draft=True)
    assert compiled["steps"][-1]["risk"] == "critical"
    assert compiled["steps"][-1]["requires_approval"] is True

    bad_approval = _base_draft()
    bad_approval["steps"].append(
        {
            "id": "app_1",
            "type": "approval",
            "params": {"prompt": "Allow?", "default": True},
            "inputs": [],
            "outputs": [],
        }
    )
    with pytest.raises(SchemaValidationError):
        validate_and_compile_workflow(bad_approval, is_model_draft=True)
