"""JSON Schema loader and Draft 2020-12 validator cache."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from .config import get_schemas_dir
from .models import SchemaValidationError

SCHEMA_FILES: dict[str, str] = {
    "workflow": "workflow.schema.json",
    "planner_draft": "planner_draft.schema.json",
    "manifest": "manifest.schema.json",
    "checksums": "checksums.schema.json",
    "journal_entry": "journal_entry.schema.json",
}


@lru_cache(maxsize=1)
def _load_schemas_and_registry() -> tuple[dict[str, dict[str, Any]], Registry]:
    schemas_dir = get_schemas_dir()
    loaded: dict[str, dict[str, Any]] = {}
    registry = Registry()
    for key, filename in SCHEMA_FILES.items():
        path = schemas_dir / filename
        data = json.loads(path.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(data)
        loaded[key] = data
        if "$id" in data:
            registry = registry.with_resource(data["$id"], Resource.from_contents(data))
    return loaded, registry


def load_schema(schema_name: str) -> dict[str, Any]:
    """Return a loaded JSON Schema dict by short name (e.g. 'workflow')."""
    schemas, _ = _load_schemas_and_registry()
    if schema_name not in schemas:
        raise KeyError(f"Unknown schema: {schema_name!r}")
    return schemas[schema_name]


@lru_cache(maxsize=16)
def get_validator(schema_name: str) -> Draft202012Validator:
    """Return a cached Draft 2020-12 validator for the named schema."""
    schemas, registry = _load_schemas_and_registry()
    if schema_name not in schemas:
        raise KeyError(f"Unknown schema: {schema_name!r}")
    return Draft202012Validator(schemas[schema_name], registry=registry)


def validate_against_schema(schema_name: str, instance: Any) -> None:
    """Validate instance against a named schema, raising SchemaValidationError on failure."""
    validator = get_validator(schema_name)
    errors = sorted(validator.iter_errors(instance), key=lambda err: list(err.absolute_path))
    if errors:
        messages = []
        for err in errors:
            path = ".".join(str(p) for p in err.absolute_path) or "<root>"
            messages.append(f"{path}: {err.message}")
        raise SchemaValidationError(
            f"Schema validation failed for '{schema_name}': " + "; ".join(messages[:5]),
            errors=messages,
        )
