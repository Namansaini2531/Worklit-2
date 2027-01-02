"""Workflow planner & chat-edit pipeline with strict validation and one repair attempt."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from .catalogue import compute_risk_summary, validate_and_compile_workflow
from .diff import bump_version, diff_workflows
from .model_adapter import ModelAdapter, _strip_json_fence
from .models import ModelResponseError, SchemaValidationError, SecretViolationError, WorkletError
from .prompts import build_edit_messages, build_planner_messages, build_repair_messages

MAX_REPAIR_ATTEMPTS = 1


@dataclass(frozen=True)
class PlanResult:
    workflow: dict[str, Any]
    plan_en: str
    plan_hi: str
    repaired: bool
    attempts: int
    risk_summary: dict[str, Any]
    plan_mr: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "workflow": self.workflow,
            "plan_en": self.plan_en,
            "plan_hi": self.plan_hi,
            "plan_mr": self.plan_mr or describe_workflow_plain(self.workflow, language="mr"),
            "repaired": self.repaired,
            "attempts": self.attempts,
            "risk_summary": self.risk_summary,
        }


@dataclass(frozen=True)
class EditResult:
    workflow: dict[str, Any]
    diff: dict[str, Any]
    plan_en: str
    plan_hi: str
    repaired: bool
    attempts: int
    plan_mr: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "workflow": self.workflow,
            "diff": self.diff,
            "plan_en": self.plan_en,
            "plan_hi": self.plan_hi,
            "plan_mr": self.plan_mr or describe_workflow_plain(self.workflow, language="mr"),
            "repaired": self.repaired,
            "attempts": self.attempts,
        }


def _parse_json_object(raw_text: str) -> dict[str, Any]:
    cleaned = _strip_json_fence(raw_text)
    if not cleaned:
        raise ValueError("Model returned an empty response.")
    data = json.loads(cleaned)
    if not isinstance(data, dict):
        raise ValueError("Expected a single JSON object at the top level.")
    return data


def _extract_error_list(exc: Exception) -> list[str]:
    if isinstance(exc, SchemaValidationError):
        return list(exc.errors)
    return [str(exc)]


def _draft_with_single_repair(
    adapter: ModelAdapter,
    messages: list[dict[str, str]],
    *,
    timeout_s: float = 45.0,
) -> tuple[dict[str, Any], bool, int]:
    """Call model, parse & validate draft JSON, and allow at most ONE repair attempt."""
    current_messages = messages
    last_errors: list[str] = []

    for attempt in range(1, MAX_REPAIR_ATTEMPTS + 2):
        response = adapter.generate_json(current_messages, timeout_s=timeout_s)
        try:
            raw_obj = _parse_json_object(response.text)
            compiled = validate_and_compile_workflow(raw_obj, is_model_draft=True, source="model")
            return compiled, (attempt > 1), attempt
        except (ValueError, json.JSONDecodeError, SchemaValidationError, SecretViolationError, WorkletError) as exc:
            last_errors = _extract_error_list(exc)
            if attempt > MAX_REPAIR_ATTEMPTS:
                break
            current_messages = build_repair_messages(messages, response.text, last_errors)

    joined = "; ".join(last_errors[:4])
    raise ModelResponseError(
        message_en=(
            f"The model did not produce a valid workflow after 1 repair attempt ({joined}). "
            "Try editing the steps manually or start from a ready template."
        ),
        message_hi=(
            f"एक सुधार प्रयास के बाद भी मॉडल मान्य वर्कफ़्लो नहीं बना सका ({joined})। "
            "चरणों को मैन्युअल रूप से संपादित करें या तैयार टेम्पलेट से शुरू करें।"
        ),
    )


def draft_workflow(
    adapter: ModelAdapter,
    user_request: str,
    *,
    language: str = "en",
    available_roles: list[str] | None = None,
    timeout_s: float = 45.0,
) -> PlanResult:
    """Turn English, Hindi, or Marathi user text into a validated workflow + plain-language plan."""
    if not user_request.strip():
        raise SchemaValidationError("Workflow request cannot be empty.")
    lang = language if language in {"en", "hi", "mr"} else "en"
    messages = build_planner_messages(user_request, language=lang, available_roles=available_roles)
    compiled, repaired, attempts = _draft_with_single_repair(adapter, messages, timeout_s=timeout_s)
    return PlanResult(
        workflow=compiled,
        plan_en=describe_workflow_plain(compiled, language="en"),
        plan_hi=describe_workflow_plain(compiled, language="hi"),
        plan_mr=describe_workflow_plain(compiled, language="mr"),
        repaired=repaired,
        attempts=attempts,
        risk_summary=compute_risk_summary(compiled),
    )


def edit_workflow_with_model(
    adapter: ModelAdapter,
    current_workflow: dict[str, Any],
    edit_instruction: str,
    *,
    language: str = "en",
    timeout_s: float = 45.0,
) -> EditResult:
    """Apply a chat edit to an existing workflow, returning a new version and permission diff."""
    if not edit_instruction.strip():
        raise SchemaValidationError("Edit instruction cannot be empty.")
    lang = language if language in {"en", "hi", "mr"} else current_workflow.get("language", "en")
    messages = build_edit_messages(current_workflow, edit_instruction, language=lang)
    updated, repaired, attempts = _draft_with_single_repair(adapter, messages, timeout_s=timeout_s)

    # Preserve original workflow identity across chat edits.
    updated["id"] = current_workflow["id"]
    diff = diff_workflows(current_workflow, updated)
    bump_part = "minor" if diff["permissions"]["has_new_permissions"] else "patch"
    updated["version"] = bump_version(current_workflow["version"], bump_part)
    # Recompute diff with bumped version number included.
    diff = diff_workflows(current_workflow, updated)

    return EditResult(
        workflow=updated,
        diff=diff,
        plan_en=describe_workflow_plain(updated, language="en"),
        plan_hi=describe_workflow_plain(updated, language="hi"),
        plan_mr=describe_workflow_plain(updated, language="mr"),
        repaired=repaired,
        attempts=attempts,
    )


_STEP_PLAIN_EN: dict[str, str] = {
    "scan_folder": "Scan folder '{folder}' to list files (names, sizes, dates).",
    "find_files": "Find matching files inside '{folder}'.",
    "read_snippet": "Read a short preview snippet from '{path}' as untrusted data.",
    "check_rubric": "Check collected files against the required checklist.",
    "classify": "Ask the AI model to classify items into fixed categories.",
    "summarise": "Ask the AI model to summarise untrusted text snippets.",
    "rename_copy": "Create renamed copies in '{dst_folder}' without modifying originals.",
    "move": "Move files safely inside allowed folders (or to Kitbag trash if requested).",
    "zip": "Bundle selected files into zip archive '{dst_zip}'.",
    "write_report": "Write a report file at '{dst_path}'.",
    "browser_goto": "Open allowlisted page '{url}' in the browser.",
    "browser_click": "Click a page control ({action_kind}).",
    "browser_fill": "Fill a non-password form field in the browser.",
    "browser_upload": "Upload file '{file}' to the allowlisted website.",
    "browser_download": "Download a file into '{dst_folder}'.",
    "browser_verify": "Verify the expected page state or receipt.",
    "approval": "Pause and ask for your explicit approval (default: No).",
    "run_workflow": "Chain saved workflow '{workflow_id}'.",
}

_STEP_PLAIN_HI: dict[str, str] = {
    "scan_folder": "फ़ोल्डर '{folder}' को स्कैन कर फ़ाइलों के नाम, आकार और तारीख सूचीबद्ध करें।",
    "find_files": "फ़ोल्डर '{folder}' में मेल खाने वाली फ़ाइलें खोजें।",
    "read_snippet": "'{path}' से छोटा अंश अविश्वसनीय डेटा के रूप में पढ़ें।",
    "check_rubric": "इकट्ठी फ़ाइलों को ज़रूरी चेकलिस्ट से जाँचें।",
    "classify": "AI मॉडल से फ़ाइलों को तय श्रेणियों में बाँटें।",
    "summarise": "AI मॉडल से अविश्वसनीय टेक्स्ट का सारांश बनाएँ।",
    "rename_copy": "मूल फ़ाइल बदले बिना '{dst_folder}' में नए नाम से प्रतियाँ बनाएँ।",
    "move": "फ़ाइलों को अनुमत फ़ोल्डरों में सुरक्षित रूप से ले जाएँ (या ट्रैश में भेजें)।",
    "zip": "चुनी हुई फ़ाइलों को '{dst_zip}' ज़िप में पैक करें।",
    "write_report": "'{dst_path}' पर रिपोर्ट फ़ाइल लिखें।",
    "browser_goto": "ब्राउज़र में अनुमत पृष्ठ '{url}' खोलें।",
    "browser_click": "पृष्ठ पर बटन/नियंत्रण ({action_kind}) दबाएँ।",
    "browser_fill": "ब्राउज़र में गैर-पासवर्ड फ़ॉर्म फ़ील्ड भरें।",
    "browser_upload": "अनुमत वेबसाइट पर '{file}' अपलोड करें।",
    "browser_download": "'{dst_folder}' में फ़ाइल डाउनलोड करें।",
    "browser_verify": "अपेक्षित पृष्ठ या रसीद की पुष्टि करें।",
    "approval": "रुकें और आपकी स्पष्ट अनुमति लें (डिफ़ॉल्ट: नहीं)।",
    "run_workflow": "सहेजा गया वर्कफ़्लो '{workflow_id}' चलाएँ।",
}


_STEP_PLAIN_MR: dict[str, str] = {
    "scan_folder": "'{folder}' फोल्डर स्कॅन करून फाइल्सची नावे, आकार आणि तारखांची यादी करा.",
    "find_files": "'{folder}' फोल्डरमध्ये जुळणाऱ्या फाइल्स शोधा.",
    "read_snippet": "'{path}' मधून लहान भाग अविश्वसनीय डेटा म्हणून वाचा.",
    "check_rubric": "गोळा केलेल्या फाइल्स आवश्यक चेकलिस्टनुसार तपासा.",
    "classify": "AI मॉडेलकडून फाइल्स ठरलेल्या गटांमध्ये विभागा.",
    "summarise": "AI मॉडेलकडून अविश्वसनीय मजकुराचा सारांश तयार करा.",
    "rename_copy": "मूळ फाइल न बदलता '{dst_folder}' मध्ये नवीन नावाने प्रती तयार करा.",
    "move": "फाइल्स परवानगी असलेल्या फोल्डरमध्ये सुरक्षितपणे हलवा (किंवा ट्रॅशमध्ये पाठवा).",
    "zip": "निवडलेल्या फाइल्स '{dst_zip}' झिपमध्ये पॅक करा.",
    "write_report": "'{dst_path}' येथे अहवाल फाइल लिहा.",
    "browser_goto": "ब्राउझरमध्ये परवानगी असलेले '{url}' पृष्ठ उघडा.",
    "browser_click": "पृष्ठावरील बटन/नियंत्रण ({action_kind}) दाबा.",
    "browser_fill": "ब्राउझरमध्ये पासवर्ड नसलेले फॉर्म फील्ड भरा.",
    "browser_upload": "परवानगी असलेल्या वेबसाइटवर '{file}' अपलोड करा.",
    "browser_download": "'{dst_folder}' मध्ये फाइल डाउनलोड करा.",
    "browser_verify": "अपेक्षित पृष्ठ किंवा पावतीची खात्री करा.",
    "approval": "थांबा आणि तुमची स्पष्ट परवानगी घ्या (डिफॉल्ट: नाही).",
    "run_workflow": "जतन केलेला वर्कफ्लो '{workflow_id}' चालवा.",
}


def describe_workflow_plain(workflow: dict[str, Any], *, language: str = "en") -> str:
    """Render a compiled workflow into readable plain-language steps and permissions."""
    is_hi = language == "hi"
    is_mr = language == "mr"
    templates = _STEP_PLAIN_MR if is_mr else (_STEP_PLAIN_HI if is_hi else _STEP_PLAIN_EN)
    lines: list[str] = [
        f"{workflow['name']} (v{workflow['version']})"
    ]
    if workflow.get("description"):
        lines.append(workflow["description"])
    lines.append("")
    lines.append("टप्पे:" if is_mr else ("चरण:" if is_hi else "Steps:"))

    for idx, step in enumerate(workflow["steps"], start=1):
        params = step["params"]
        safe_params = {
            "folder": params.get("folder", ""),
            "path": params.get("path", ""),
            "dst_folder": params.get("dst_folder", ""),
            "dst_zip": params.get("dst_zip", ""),
            "dst_path": params.get("dst_path", ""),
            "url": params.get("url", ""),
            "file": params.get("file", ""),
            "action_kind": params.get("action_kind", "click"),
            "workflow_id": params.get("workflow_id", ""),
        }
        if step["type"] == "move" and params.get("to_trash"):
            desc = (
                "फाइल Kitbag ट्रॅशमध्ये हलवा."
                if is_mr
                else ("फ़ाइल को Kitbag ट्रैश में भेजें।" if is_hi else "Move file to Kitbag trash.")
            )
        else:
            desc = step.get("label") or templates[step["type"]].format(**safe_params)
        approval_tag = (
            (" [परवानगी आवश्यक]" if is_mr else (" [अनुमति आवश्यक]" if is_hi else " [approval required]"))
            if step.get("requires_approval")
            else ""
        )
        lines.append(f"{idx}. [{step['risk']}] {desc}{approval_tag}")

    perms = workflow["permissions"]
    lines.append("")
    if is_mr:
        lines.append(
            f"परवानग्या — वाचन: {perms['read_roles'] or ['काही नाही']}, "
            f"लेखन: {perms['write_roles'] or ['काही नाही']}, "
            f"डोमेन: {perms['network_domains'] or ['काही नाही']}, "
            f"बाह्य क्रिया: {perms['external_actions'] or ['काही नाही']}"
        )
    elif is_hi:
        lines.append(
            f"अनुमतियाँ — पढ़ना: {perms['read_roles'] or ['कोई नहीं']}, "
            f"लिखना: {perms['write_roles'] or ['कोई नहीं']}, "
            f"डोमेन: {perms['network_domains'] or ['कोई नहीं']}, "
            f"बाहरी क्रियाएँ: {perms['external_actions'] or ['कोई नहीं']}"
        )
    else:
        lines.append(
            f"Permissions — read: {perms['read_roles'] or ['none']}, "
            f"write: {perms['write_roles'] or ['none']}, "
            f"domains: {perms['network_domains'] or ['none']}, "
            f"external actions: {perms['external_actions'] or ['none']}"
        )
    return "\n".join(lines)
