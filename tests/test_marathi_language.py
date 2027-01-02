"""Tests for Marathi ('mr') language support across schemas, i18n, planner, journal, and API."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from worklet.catalogue import validate_and_compile_workflow
from worklet.i18n import is_devanagari_present, t
from worklet.journal import RunJournal, format_log_lines
from worklet.planner import describe_workflow_plain
from worklet.schemas import validate_against_schema
from worklet.server import create_app
from worklet.templates import get_template


def test_marathi_i18n_and_devanagari() -> None:
    msg = t("blocked_domain", "mr")
    assert "डोमेन" in msg
    assert is_devanagari_present(msg)
    assert t("model_offline", "mr") != t("model_offline", "hi")


def test_marathi_schema_and_plain_description() -> None:
    draft = {
        "schema_version": "1.0",
        "id": "marathi_demo",
        "name": "मराठी डेमो",
        "version": "1.0.0",
        "description": "फोल्डर स्कॅन करून अहवाल लिहा.",
        "language": "mr",
        "roles": {
            "lab_folder": {"description": "लॅब फोल्डर", "kind": "folder", "required": True},
        },
        "allowed_domains": [],
        "steps": [
            {
                "id": "scan_1",
                "type": "scan_folder",
                "params": {"folder": "{lab_folder}"},
                "inputs": [],
                "outputs": [],
                "retry": 0,
                "repeat_safe": True,
            },
        ],
    }
    validate_against_schema("planner_draft", draft)
    compiled = validate_and_compile_workflow(draft, is_model_draft=True)
    assert compiled["language"] == "mr"
    validate_against_schema("workflow", compiled)

    plan_mr = describe_workflow_plain(compiled, language="mr")
    assert "टप्पे:" in plan_mr
    assert "परवानग्या" in plan_mr


def test_marathi_journal_format_with_and_without_message_mr(tmp_path: Path) -> None:
    journal = RunJournal(tmp_path / "run.jsonl", "run_mr", "wf_mr")
    journal.record(
        phase="info",
        action="check",
        status="ok",
        reason="ok",
        message_en="Scanned folder.",
        message_hi="फ़ोल्डर स्कैन किया गया।",
    )
    journal.record(
        phase="info",
        action="check",
        status="ok",
        reason="ok",
        message_en="Wrote report.",
        message_hi="रिपोर्ट लिखी गई।",
        # Optional field validated by schema when present.
    )
    entries = journal.read_entries()
    # Fallback to Hindi when message_mr is absent.
    lines_fallback = format_log_lines(entries, "mr")
    assert "फ़ोल्डर स्कैन किया गया।" in lines_fallback[0]

    entries[1]["message_mr"] = "अहवाल तयार झाला."
    validate_against_schema("journal_entry", entries[1])
    lines_mr = format_log_lines(entries, "mr")
    assert "अहवाल तयार झाला." in lines_mr[1]


def test_api_accepts_marathi_settings_and_returns_plan_mr(tmp_path: Path) -> None:
    app = create_app(data_dir=str(tmp_path / "worklet_app"), launch_token="test-mr-token")
    client = TestClient(app)
    headers = {"X-Worklet-Token": "test-mr-token"}

    res = client.post("/api/settings", headers=headers, json={"language": "mr"})
    assert res.status_code == 200
    assert res.json()["language"] == "mr"

    tpl_id = "study_folder_organizer"
    wf = get_template(tpl_id)
    tpl_res = client.get(f"/api/templates/{tpl_id}", headers=headers)
    assert tpl_res.status_code == 200
    body = tpl_res.json()
    assert "plan_mr" in body
    assert "टप्पे:" in body["plan_mr"]
    assert wf["id"] == tpl_id
