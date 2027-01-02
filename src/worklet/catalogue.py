"""Step catalogue, code-side risk computation, and strict workflow validator."""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from typing import Any, Callable
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator

from .models import (
    HardcodedPathError,
    RiskLevel,
    SchemaValidationError,
    SecretViolationError,
    UnknownStepError,
    max_risk,
)
from .schemas import validate_against_schema
from .security import is_password_like_field, is_sensitive_filename

# Matches role templates like "{lab_folder}" or "{lab_folder}/sub/file.pdf"
ROLE_TEMPLATE_RE = re.compile(r"^\{([a-z][a-z0-9_]{0,39})\}(?:/(.*))?$")
STEP_REF_RE = re.compile(r"^step:([a-zA-Z0-9][a-zA-Z0-9_-]{0,63})\.([a-z][a-z0-9_]{0,63})$")

# Patterns indicating hardcoded user/OS absolute paths (Rule 3).
_WINDOWS_ABS_RE = re.compile(r"^[a-zA-Z]:[\\/]")
_WINDOWS_DRIVE_REL_RE = re.compile(r"^[a-zA-Z]:[^\\/]")
_UNC_PATH_RE = re.compile(r"^\\\\[^\\]")
_POSIX_ABS_RE = re.compile(r"^/(?:Users|home|etc|var|tmp|opt|usr|root|Windows|Program Files|mnt|c)/", re.IGNORECASE)

ACTION_KINDS = ("click", "submit", "send", "pay", "delete", "upload")
HIGH_RISK_BROWSER_ACTIONS = frozenset({"submit", "send", "pay", "delete", "upload"})


@dataclass(frozen=True)
class StepSpec:
    type: str
    category: str
    summary: str
    uses_model: bool
    requires_browser: bool
    reversible: bool
    default_repeat_safe: bool
    default_retry: int
    param_schema: dict[str, Any]
    risk_fn: Callable[[dict[str, Any]], RiskLevel]
    approval_fn: Callable[[dict[str, Any]], bool]
    force_non_repeat_safe_fn: Callable[[dict[str, Any]], bool] = lambda _p: False


def _obj_schema(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": required or [],
        "properties": properties,
    }


def _browser_click_risk(params: dict[str, Any]) -> RiskLevel:
    kind = params.get("action_kind", "click")
    if kind == "pay":
        return RiskLevel.CRITICAL
    if kind in HIGH_RISK_BROWSER_ACTIONS:
        return RiskLevel.HIGH
    return RiskLevel.MEDIUM


def _browser_click_approval(params: dict[str, Any]) -> bool:
    return params.get("action_kind", "click") in HIGH_RISK_BROWSER_ACTIONS


def _move_risk(params: dict[str, Any]) -> RiskLevel:
    if params.get("to_trash"):
        return RiskLevel.HIGH
    return RiskLevel.MEDIUM


def _move_approval(params: dict[str, Any]) -> bool:
    return bool(params.get("to_trash") or params.get("require_approval", False))


def _is_sensitive_param_path(params: dict[str, Any]) -> bool:
    for key in ("path", "target", "src", "file", "pattern"):
        val = params.get(key)
        if isinstance(val, str) and is_sensitive_filename(val):
            return True
    return False


_ROLE_OR_REL = {"type": "string", "minLength": 1, "maxLength": 260}
_SELECTOR_SCHEMA = _obj_schema(
    {
        "role": {"type": "string", "maxLength": 64},
        "name": {"type": "string", "maxLength": 160},
        "label": {"type": "string", "maxLength": 160},
        "text": {"type": "string", "maxLength": 200},
        "placeholder": {"type": "string", "maxLength": 160},
        "test_id": {"type": "string", "maxLength": 120},
    },
)

STEP_CATALOGUE: dict[str, StepSpec] = {
    "scan_folder": StepSpec(
        type="scan_folder",
        category="fs_read",
        summary="List file metadata (names, sizes, dates) inside an allowed folder.",
        uses_model=False,
        requires_browser=False,
        reversible=True,
        default_repeat_safe=True,
        default_retry=1,
        param_schema=_obj_schema(
            {
                "folder": _ROLE_OR_REL,
                "recursive": {"type": "boolean"},
                "include_extensions": {"type": "array", "items": {"type": "string", "maxLength": 16}, "maxItems": 32},
                "max_files": {"type": "integer", "minimum": 1, "maximum": 5000},
            },
            required=["folder"],
        ),
        risk_fn=lambda _p: RiskLevel.LOW,
        approval_fn=lambda _p: False,
    ),
    "find_files": StepSpec(
        type="find_files",
        category="fs_read",
        summary="Find files matching name patterns or metadata hints inside an allowed folder.",
        uses_model=False,
        requires_browser=False,
        reversible=True,
        default_repeat_safe=True,
        default_retry=1,
        param_schema=_obj_schema(
            {
                "folder": _ROLE_OR_REL,
                "pattern": {"type": "string", "minLength": 1, "maxLength": 120},
                "extensions": {"type": "array", "items": {"type": "string", "maxLength": 16}, "maxItems": 32},
                "content_hints": {"type": "array", "items": {"type": "string", "maxLength": 80}, "maxItems": 20},
                "max_results": {"type": "integer", "minimum": 1, "maximum": 500},
            },
            required=["folder"],
        ),
        risk_fn=lambda p: RiskLevel.CRITICAL if _is_sensitive_param_path(p) else RiskLevel.LOW,
        approval_fn=lambda p: _is_sensitive_param_path(p),
    ),
    "read_snippet": StepSpec(
        type="read_snippet",
        category="fs_read",
        summary="Read a bounded text snippet from a document as untrusted data.",
        uses_model=False,
        requires_browser=False,
        reversible=True,
        default_repeat_safe=True,
        default_retry=1,
        param_schema=_obj_schema(
            {
                "path": _ROLE_OR_REL,
                "max_chars": {"type": "integer", "minimum": 64, "maximum": 20000},
            },
            required=["path"],
        ),
        risk_fn=lambda p: RiskLevel.CRITICAL if _is_sensitive_param_path(p) else RiskLevel.LOW,
        approval_fn=lambda p: _is_sensitive_param_path(p),
    ),
    "check_rubric": StepSpec(
        type="check_rubric",
        category="fs_read",
        summary="Check collected files against a checklist of required items and formats.",
        uses_model=False,
        requires_browser=False,
        reversible=True,
        default_repeat_safe=True,
        default_retry=0,
        param_schema=_obj_schema(
            {
                "required_items": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 50,
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["label", "pattern"],
                        "properties": {
                            "label": {"type": "string", "minLength": 1, "maxLength": 120},
                            "pattern": {"type": "string", "minLength": 1, "maxLength": 120},
                            "extensions": {"type": "array", "items": {"type": "string", "maxLength": 16}},
                            "max_size_mb": {"type": "number", "minimum": 0.01, "maximum": 500},
                        },
                    },
                },
                "source_folder": _ROLE_OR_REL,
            },
            required=["required_items"],
        ),
        risk_fn=lambda _p: RiskLevel.LOW,
        approval_fn=lambda _p: False,
    ),
    "classify": StepSpec(
        type="classify",
        category="model",
        summary="Use the configured AI model to classify items into fixed categories.",
        uses_model=True,
        requires_browser=False,
        reversible=True,
        default_repeat_safe=True,
        default_retry=1,
        param_schema=_obj_schema(
            {
                "categories": {
                    "type": "array",
                    "minItems": 2,
                    "maxItems": 24,
                    "items": {"type": "string", "minLength": 1, "maxLength": 64},
                },
                "instruction": {"type": "string", "minLength": 1, "maxLength": 400},
            },
            required=["categories"],
        ),
        risk_fn=lambda _p: RiskLevel.LOW,
        approval_fn=lambda _p: False,
    ),
    "summarise": StepSpec(
        type="summarise",
        category="model",
        summary="Use the configured AI model to summarise untrusted text snippets.",
        uses_model=True,
        requires_browser=False,
        reversible=True,
        default_repeat_safe=True,
        default_retry=1,
        param_schema=_obj_schema(
            {
                "max_sentences": {"type": "integer", "minimum": 1, "maximum": 12},
                "language": {"type": "string", "enum": ["en", "hi", "mr"]},
                "instruction": {"type": "string", "maxLength": 400},
            },
        ),
        risk_fn=lambda _p: RiskLevel.LOW,
        approval_fn=lambda _p: False,
    ),
    "rename_copy": StepSpec(
        type="rename_copy",
        category="fs_write",
        summary="Copy files to a destination folder with standardized names (never overwrites).",
        uses_model=False,
        requires_browser=False,
        reversible=True,
        default_repeat_safe=False,
        default_retry=0,
        param_schema=_obj_schema(
            {
                "src": _ROLE_OR_REL,
                "dst_folder": _ROLE_OR_REL,
                "name_template": {"type": "string", "minLength": 1, "maxLength": 120},
                "target_name": {"type": "string", "minLength": 1, "maxLength": 120},
            },
            required=["dst_folder"],
        ),
        risk_fn=lambda p: RiskLevel.CRITICAL if _is_sensitive_param_path(p) else RiskLevel.MEDIUM,
        approval_fn=lambda p: _is_sensitive_param_path(p),
    ),
    "move": StepSpec(
        type="move",
        category="fs_write",
        summary="Move files inside allowed folders or send to Kitbag trash (never overwrites).",
        uses_model=False,
        requires_browser=False,
        reversible=True,
        default_repeat_safe=False,
        default_retry=0,
        param_schema=_obj_schema(
            {
                "src": _ROLE_OR_REL,
                "dst_folder": _ROLE_OR_REL,
                "target_name": {"type": "string", "maxLength": 120},
                "to_trash": {"type": "boolean"},
                "require_approval": {"type": "boolean"},
            },
        ),
        risk_fn=lambda p: RiskLevel.CRITICAL if _is_sensitive_param_path(p) else _move_risk(p),
        approval_fn=lambda p: _is_sensitive_param_path(p) or _move_approval(p),
    ),
    "zip": StepSpec(
        type="zip",
        category="fs_write",
        summary="Package selected files into a single zip archive inside an allowed folder.",
        uses_model=False,
        requires_browser=False,
        reversible=True,
        default_repeat_safe=False,
        default_retry=0,
        param_schema=_obj_schema(
            {
                "src_folder": _ROLE_OR_REL,
                "dst_zip": _ROLE_OR_REL,
                "include_patterns": {"type": "array", "items": {"type": "string", "maxLength": 120}, "maxItems": 32},
            },
            required=["dst_zip"],
        ),
        risk_fn=lambda _p: RiskLevel.MEDIUM,
        approval_fn=lambda _p: False,
    ),
    "write_report": StepSpec(
        type="write_report",
        category="fs_write",
        summary="Write a plain-language summary or audit report file (never overwrites).",
        uses_model=False,
        requires_browser=False,
        reversible=True,
        default_repeat_safe=False,
        default_retry=0,
        param_schema=_obj_schema(
            {
                "dst_path": _ROLE_OR_REL,
                "format": {"type": "string", "enum": ["md", "txt", "json"]},
                "title": {"type": "string", "maxLength": 120},
                "language": {"type": "string", "enum": ["en", "hi", "mr"]},
            },
            required=["dst_path"],
        ),
        risk_fn=lambda _p: RiskLevel.MEDIUM,
        approval_fn=lambda _p: False,
    ),
    "browser_goto": StepSpec(
        type="browser_goto",
        category="browser",
        summary="Navigate the browser to a URL on an allowlisted domain.",
        uses_model=False,
        requires_browser=True,
        reversible=True,
        default_repeat_safe=True,
        default_retry=1,
        param_schema=_obj_schema(
            {
                "url": {"type": "string", "minLength": 1, "maxLength": 512},
            },
            required=["url"],
        ),
        risk_fn=lambda _p: RiskLevel.MEDIUM,
        approval_fn=lambda _p: False,
    ),
    "browser_click": StepSpec(
        type="browser_click",
        category="browser",
        summary="Click an element located by role, label, or text. Submit/send/pay/delete require approval.",
        uses_model=False,
        requires_browser=True,
        reversible=False,
        default_repeat_safe=False,
        default_retry=1,
        param_schema=_obj_schema(
            {
                "selector": _SELECTOR_SCHEMA,
                "action_kind": {"type": "string", "enum": list(ACTION_KINDS)},
                "expected_text": {"type": "string", "maxLength": 200},
            },
            required=["selector"],
        ),
        risk_fn=_browser_click_risk,
        approval_fn=_browser_click_approval,
        force_non_repeat_safe_fn=lambda p: p.get("action_kind", "click") in HIGH_RISK_BROWSER_ACTIONS,
    ),
    "browser_fill": StepSpec(
        type="browser_fill",
        category="browser",
        summary="Fill a non-sensitive form field (passwords, OTPs, and API keys are always refused).",
        uses_model=False,
        requires_browser=True,
        reversible=False,
        default_repeat_safe=True,
        default_retry=1,
        param_schema=_obj_schema(
            {
                "selector": _SELECTOR_SCHEMA,
                "value": {"type": "string", "maxLength": 1000},
                "value_from": {"type": "string", "maxLength": 160},
            },
            required=["selector"],
        ),
        risk_fn=lambda _p: RiskLevel.MEDIUM,
        approval_fn=lambda _p: False,
    ),
    "browser_upload": StepSpec(
        type="browser_upload",
        category="browser",
        summary="Upload an approved file from an allowed folder to an allowlisted website.",
        uses_model=False,
        requires_browser=True,
        reversible=False,
        default_repeat_safe=False,
        default_retry=0,
        param_schema=_obj_schema(
            {
                "selector": _SELECTOR_SCHEMA,
                "file": _ROLE_OR_REL,
            },
            required=["selector"],
        ),
        risk_fn=lambda p: RiskLevel.CRITICAL if _is_sensitive_param_path(p) else RiskLevel.HIGH,
        approval_fn=lambda _p: True,
        force_non_repeat_safe_fn=lambda _p: True,
    ),
    "browser_download": StepSpec(
        type="browser_download",
        category="browser",
        summary="Download a file from an allowlisted website into an allowed folder.",
        uses_model=False,
        requires_browser=True,
        reversible=True,
        default_repeat_safe=False,
        default_retry=1,
        param_schema=_obj_schema(
            {
                "selector": _SELECTOR_SCHEMA,
                "dst_folder": _ROLE_OR_REL,
                "expected_filename": {"type": "string", "maxLength": 120},
            },
            required=["dst_folder"],
        ),
        risk_fn=lambda _p: RiskLevel.MEDIUM,
        approval_fn=lambda _p: False,
    ),
    "browser_verify": StepSpec(
        type="browser_verify",
        category="browser",
        summary="Verify the current browser page URL or expected visible text/receipt.",
        uses_model=False,
        requires_browser=True,
        reversible=True,
        default_repeat_safe=True,
        default_retry=1,
        param_schema=_obj_schema(
            {
                "expected_url_contains": {"type": "string", "maxLength": 200},
                "expected_text": {"type": "string", "maxLength": 200},
                "save_receipt_to": _ROLE_OR_REL,
            },
        ),
        risk_fn=lambda _p: RiskLevel.LOW,
        approval_fn=lambda _p: False,
    ),
    "approval": StepSpec(
        type="approval",
        category="control",
        summary="Pause the run and ask the user for explicit approval (default is No).",
        uses_model=False,
        requires_browser=False,
        reversible=True,
        default_repeat_safe=False,
        default_retry=0,
        param_schema=_obj_schema(
            {
                "prompt": {"type": "string", "minLength": 1, "maxLength": 400},
                "prompt_hi": {"type": "string", "maxLength": 400},
                "action_summary": {"type": "string", "maxLength": 240},
                "default": {"const": False},
            },
            required=["prompt"],
        ),
        risk_fn=lambda _p: RiskLevel.LOW,
        approval_fn=lambda _p: True,
        force_non_repeat_safe_fn=lambda _p: True,
    ),
    "run_workflow": StepSpec(
        type="run_workflow",
        category="chain",
        summary="Chain another saved workflow, passing outputs into its mapped input roles.",
        uses_model=False,
        requires_browser=False,
        reversible=False,
        default_repeat_safe=False,
        default_retry=0,
        param_schema=_obj_schema(
            {
                "workflow_id": {"type": "string", "pattern": "^[a-z0-9][a-z0-9_-]{0,62}$"},
                "role_inputs": {
                    "type": "object",
                    "additionalProperties": {"type": "string", "maxLength": 260},
                },
            },
            required=["workflow_id"],
        ),
        risk_fn=lambda _p: RiskLevel.HIGH,
        approval_fn=lambda _p: True,
        force_non_repeat_safe_fn=lambda _p: True,
    ),
}


def export_catalogue_metadata() -> list[dict[str, Any]]:
    """Return a JSON-serializable overview of all step types for UI/planner prompts."""
    items: list[dict[str, Any]] = []
    for spec in STEP_CATALOGUE.values():
        items.append(
            {
                "type": spec.type,
                "category": spec.category,
                "summary": spec.summary,
                "uses_model": spec.uses_model,
                "requires_browser": spec.requires_browser,
                "reversible": spec.reversible,
                "default_repeat_safe": spec.default_repeat_safe,
                "default_retry": spec.default_retry,
                "param_schema": spec.param_schema,
            }
        )
    return items


def _check_domain_entry(domain: str) -> None:
    if ":" in domain:
        host, port_str = domain.rsplit(":", 1)
        if not port_str.isdigit():
            raise SchemaValidationError(f"Invalid port in allowed_domains entry: {domain!r}")
        port = int(port_str)
        if not (1 <= port <= 65535):
            raise SchemaValidationError(f"Port out of range (1..65535) in allowed_domains: {domain!r}")
    else:
        host = domain
    if not host or "*" in host:
        raise SchemaValidationError(f"Wildcard or empty domain rejected: {domain!r}")


def normalize_url_authority(url: str) -> str:
    """Parse an http(s) URL and return normalized host (with :port if explicitly present)."""
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"}:
        raise SchemaValidationError(f"Only http/https URLs are allowed, got: {url!r}")
    if parsed.username is not None or parsed.password is not None:
        raise SecretViolationError("URLs containing embedded credentials are forbidden.")
    if not parsed.hostname:
        raise SchemaValidationError(f"URL is missing hostname: {url!r}")
    host = parsed.hostname.lower()
    if parsed.port is not None:
        return f"{host}:{parsed.port}"
    return host


def is_url_domain_allowed(url: str, allowed_domains: list[str] | set[str]) -> bool:
    """Check whether a URL's exact host (or host:port) is in allowed_domains."""
    authority = normalize_url_authority(url)
    host_only = authority.rsplit(":", 1)[0] if ":" in authority else authority
    allowed_set = {d.lower() for d in allowed_domains}
    if authority in allowed_set:
        return True
    # Allow exact hostname entry only when no port is specified on the URL.
    return ":" not in authority and host_only in allowed_set


def _check_no_hardcoded_or_traversal_path(value: str, *, field: str, declared_roles: set[str]) -> None:
    if "\x00" in value:
        raise HardcodedPathError(f"Null byte rejected in {field}: {value!r}")
    if _WINDOWS_ABS_RE.match(value) or _WINDOWS_DRIVE_REL_RE.match(value) or _UNC_PATH_RE.match(value):
        raise HardcodedPathError(f"Hardcoded Windows path rejected in {field}: {value!r}")
    if _POSIX_ABS_RE.match(value) or (value.startswith("/") and not value.startswith("//")):
        raise HardcodedPathError(f"Hardcoded absolute path rejected in {field}: {value!r}")
    if value.startswith("step:"):
        if not STEP_REF_RE.match(value):
            raise SchemaValidationError(f"Invalid step reference in {field}: {value!r}")
        return

    match = ROLE_TEMPLATE_RE.match(value)
    if match:
        role_name, subpath = match.group(1), match.group(2)
        if role_name not in declared_roles:
            raise SchemaValidationError(
                f"Reference to undeclared role '{{{role_name}}}' in {field}: {value!r}"
            )
        if subpath:
            _check_relative_subpath(subpath, field=field)
        return

    # Plain relative path — must not traverse upwards or use backslashes/ADS.
    if "\\" in value or ":" in value or ".." in value.split("/"):
        raise HardcodedPathError(f"Unsafe or traversal path rejected in {field}: {value!r}")


def _check_relative_subpath(subpath: str, *, field: str) -> None:
    if "\\" in subpath or ":" in subpath:
        raise HardcodedPathError(f"Backslash or drive/stream colon rejected in {field}: {subpath!r}")
    segments = [seg for seg in subpath.split("/") if seg]
    if any(seg == ".." for seg in segments):
        raise HardcodedPathError(f"Path traversal '..' rejected in {field}: {subpath!r}")


def _check_browser_fill_no_password(step_id: str, params: dict[str, Any]) -> None:
    selector = params.get("selector", {})
    for key in ("name", "label", "placeholder", "text", "test_id"):
        val = selector.get(key)
        if isinstance(val, str) and is_password_like_field(val):
            raise SecretViolationError(
                f"Step '{step_id}' attempts to fill a forbidden password/OTP/secret field ({key}={val!r})."
            )
    value = params.get("value")
    if isinstance(value, str) and value.startswith("{") and is_password_like_field(value):
        raise SecretViolationError(
            f"Step '{step_id}' attempts to bind a password/secret placeholder in browser_fill."
        )


def _extract_role_names(value: str) -> list[str]:
    match = ROLE_TEMPLATE_RE.match(value)
    return [match.group(1)] if match else []


def _compute_permissions(steps: list[dict[str, Any]], allowed_domains: list[str]) -> dict[str, list[str]]:
    read_roles: set[str] = set()
    write_roles: set[str] = set()
    delete_roles: set[str] = set()
    external_actions: set[str] = set()
    chain_workflows: set[str] = set()
    uses_browser = False

    for step in steps:
        stype = step["type"]
        params = step["params"]
        spec = STEP_CATALOGUE[stype]
        if spec.requires_browser:
            uses_browser = True

        for inp in step.get("inputs", []):
            roles = _extract_role_names(inp)
            if spec.category in {"fs_read", "model", "control"}:
                read_roles.update(roles)

        if stype in {"scan_folder", "find_files"} and "folder" in params:
            read_roles.update(_extract_role_names(params["folder"]))
        elif stype == "read_snippet" and "path" in params:
            read_roles.update(_extract_role_names(params["path"]))
        elif stype == "check_rubric" and "source_folder" in params:
            read_roles.update(_extract_role_names(params["source_folder"]))
        elif stype == "rename_copy":
            if "src" in params:
                read_roles.update(_extract_role_names(params["src"]))
            if "dst_folder" in params:
                write_roles.update(_extract_role_names(params["dst_folder"]))
        elif stype == "move":
            if "src" in params:
                roles = _extract_role_names(params["src"])
                if params.get("to_trash"):
                    delete_roles.update(roles)
                    external_actions.add("delete")
                else:
                    read_roles.update(roles)
                    write_roles.update(roles)
            if "dst_folder" in params and not params.get("to_trash"):
                write_roles.update(_extract_role_names(params["dst_folder"]))
            elif params.get("to_trash"):
                external_actions.add("delete")
        elif stype == "zip":
            if "src_folder" in params:
                read_roles.update(_extract_role_names(params["src_folder"]))
            if "dst_zip" in params:
                write_roles.update(_extract_role_names(params["dst_zip"]))
        elif stype == "write_report" and "dst_path" in params:
            write_roles.update(_extract_role_names(params["dst_path"]))
        elif stype == "browser_upload":
            external_actions.add("upload")
            if "file" in params:
                read_roles.update(_extract_role_names(params["file"]))
        elif stype == "browser_download" and "dst_folder" in params:
            write_roles.update(_extract_role_names(params["dst_folder"]))
        elif stype == "browser_verify" and "save_receipt_to" in params:
            write_roles.update(_extract_role_names(params["save_receipt_to"]))
        elif stype == "browser_click":
            kind = params.get("action_kind", "click")
            if kind in {"submit", "send", "pay", "delete", "upload"}:
                external_actions.add(kind)
        elif stype == "run_workflow":
            external_actions.add("chain")
            chain_workflows.add(params["workflow_id"])
            for val in params.get("role_inputs", {}).values():
                read_roles.update(_extract_role_names(val))

    return {
        "read_roles": sorted(read_roles),
        "write_roles": sorted(write_roles),
        "delete_roles": sorted(delete_roles),
        "network_domains": sorted(allowed_domains) if uses_browser else [],
        "external_actions": sorted(external_actions),
        "chain_workflows": sorted(chain_workflows),
    }


def compute_risk_summary(workflow: dict[str, Any]) -> dict[str, Any]:
    """Compute manifest risk_summary strictly from compiled workflow steps."""
    steps = workflow["steps"]
    overall = max_risk(*(RiskLevel(s["risk"]) for s in steps))
    return {
        "max_risk": overall.value,
        "approval_steps": sum(1 for s in steps if s.get("requires_approval")),
        "step_count": len(steps),
        "uses_model": any(STEP_CATALOGUE[s["type"]].uses_model for s in steps),
        "uses_browser": any(STEP_CATALOGUE[s["type"]].requires_browser for s in steps),
    }


_PATH_PARAM_KEYS = frozenset(
    {"folder", "source_folder", "src", "src_folder", "dst_folder", "dst_zip", "dst_path", "path", "file", "save_receipt_to"}
)


def validate_and_compile_workflow(
    raw: dict[str, Any],
    *,
    is_model_draft: bool = False,
    source: str | None = None,
) -> dict[str, Any]:
    """Validate a raw workflow or model draft and return a compiled workflow dict.

    Enforces:
    - Exact step catalogue membership (rejects unknown types explicitly)
    - Strict JSON Schema validation (draft vs compiled)
    - Per-step params schema validation
    - No hardcoded absolute paths or '..' traversal
    - No password/OTP fields in browser_fill
    - Domain allowlist enforcement on browser_goto
    - Code-computed risk, requires_approval, repeat_safe floors, and permissions
    """
    if not isinstance(raw, dict):
        raise SchemaValidationError("Workflow payload must be a JSON object.")

    # Fail fast with explicit UnknownStepError before generic schema enum error.
    raw_steps = raw.get("steps")
    if isinstance(raw_steps, list):
        for idx, step in enumerate(raw_steps):
            if isinstance(step, dict):
                stype = step.get("type")
                if stype not in STEP_CATALOGUE:
                    raise UnknownStepError(
                        f"Unknown step type at steps[{idx}]: {stype!r}. "
                        f"Allowed types: {', '.join(STEP_CATALOGUE)}."
                    )

    if is_model_draft:
        validate_against_schema("planner_draft", raw)
    else:
        validate_against_schema("workflow", raw)

    allowed_domains = [d.lower() for d in raw["allowed_domains"]]
    for domain in allowed_domains:
        _check_domain_entry(domain)

    declared_roles = set(raw["roles"].keys())
    seen_ids: set[str] = set()
    compiled_steps: list[dict[str, Any]] = []

    for step in raw["steps"]:
        step_id = step["id"]
        if step_id in seen_ids:
            raise SchemaValidationError(f"Duplicate step id: {step_id!r}")
        seen_ids.add(step_id)

        spec = STEP_CATALOGUE[step["type"]]
        params = copy.deepcopy(step["params"])

        param_validator = Draft202012Validator(spec.param_schema)
        p_errors = sorted(param_validator.iter_errors(params), key=lambda e: list(e.absolute_path))
        if p_errors:
            formatted = [
                f"steps.{step_id}.params.{'.'.join(str(p) for p in e.absolute_path) or '<root>'}: {e.message}"
                for e in p_errors
            ]
            raise SchemaValidationError(formatted[0], errors=formatted)

        for idx, inp in enumerate(step.get("inputs", [])):
            _check_no_hardcoded_or_traversal_path(
                inp,
                field=f"steps.{step_id}.inputs[{idx}]",
                declared_roles=declared_roles,
            )

        for pkey, pval in params.items():
            if pkey in _PATH_PARAM_KEYS and isinstance(pval, str):
                _check_no_hardcoded_or_traversal_path(
                    pval,
                    field=f"steps.{step_id}.params.{pkey}",
                    declared_roles=declared_roles,
                )
            elif pkey in {"target_name", "expected_filename", "name_template"} and isinstance(pval, str):
                if "/" in pval or "\\" in pval or ".." in pval or ":" in pval or "\x00" in pval:
                    raise HardcodedPathError(
                        f"Unsafe filename or template rejected in steps.{step_id}.params.{pkey}: {pval!r}"
                    )
            elif pkey == "role_inputs" and isinstance(pval, dict):
                for rk, rv in pval.items():
                    _check_no_hardcoded_or_traversal_path(
                        rv,
                        field=f"steps.{step_id}.params.role_inputs.{rk}",
                        declared_roles=declared_roles,
                    )

        if step["type"] == "browser_fill":
            _check_browser_fill_no_password(step_id, params)
        elif step["type"] == "browser_goto":
            url = params["url"]
            if not is_url_domain_allowed(url, allowed_domains):
                raise SchemaValidationError(
                    f"Step '{step_id}' targets domain not listed in allowed_domains: {url!r}"
                )

        # Always compute risk and approval policy from code; never trust input values.
        computed_risk = spec.risk_fn(params)
        computed_approval = spec.approval_fn(params)

        requested_repeat_safe = step.get("repeat_safe", spec.default_repeat_safe)
        if spec.force_non_repeat_safe_fn(params):
            effective_repeat_safe = False
        else:
            effective_repeat_safe = bool(requested_repeat_safe)

        compiled_step: dict[str, Any] = {
            "id": step_id,
            "type": step["type"],
            "params": params,
            "inputs": list(step.get("inputs", [])),
            "outputs": list(step.get("outputs", [])),
            "risk": computed_risk.value,
            "requires_approval": computed_approval,
            "retry": int(step.get("retry", spec.default_retry)),
            "repeat_safe": effective_repeat_safe,
        }
        if "label" in step:
            compiled_step["label"] = step["label"]
        if "description" in step:
            compiled_step["description"] = step["description"]
        compiled_steps.append(compiled_step)

    compiled_permissions = _compute_permissions(compiled_steps, allowed_domains)

    compiled: dict[str, Any] = {
        "schema_version": "1.0",
        "id": raw["id"],
        "name": raw["name"],
        "version": raw["version"],
        "description": raw["description"],
        "language": raw["language"],
        "roles": copy.deepcopy(raw["roles"]),
        "allowed_domains": allowed_domains,
        "permissions": compiled_permissions,
        "steps": compiled_steps,
    }
    if source is not None:
        compiled["metadata"] = {"source": source}
    elif "metadata" in raw:
        compiled["metadata"] = copy.deepcopy(raw["metadata"])

    validate_against_schema("workflow", compiled)
    return compiled
