"""Minimal SQLite metadata store inside %LOCALAPPDATA%\\Kitbag\\state\\worklet.db.

Never stores API keys, passwords, cookies, or browser profiles.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from .journal import utc_now_iso
from .models import SecretViolationError

_FORBIDDEN_SETTING_KEYS = frozenset({"api_key", "apikey", "password", "secret", "token", "cookie"})

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS workflows (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    version TEXT NOT NULL,
    max_risk TEXT NOT NULL,
    source TEXT NOT NULL,
    path TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    workflow_id TEXT NOT NULL,
    status TEXT NOT NULL,
    dry_run INTEGER NOT NULL,
    journal_path TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    summary_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS triggers (
    trigger_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    workflow_id TEXT NOT NULL,
    trigger_type TEXT NOT NULL,
    config_json TEXT NOT NULL,
    role_bindings_json TEXT NOT NULL,
    enabled INTEGER NOT NULL,
    dry_run INTEGER NOT NULL,
    cooldown_s INTEGER NOT NULL,
    last_fired_at TEXT,
    last_run_id TEXT,
    last_status TEXT,
    last_reason TEXT,
    fire_count INTEGER NOT NULL DEFAULT 0,
    state_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


class WorkletDB:
    """Thin SQLite wrapper for workflow metadata, run history, and non-secret settings."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(_SCHEMA_SQL)

    def upsert_workflow(
        self,
        *,
        workflow_id: str,
        name: str,
        version: str,
        max_risk: str,
        source: str,
        path: str,
    ) -> None:
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO workflows (id, name, version, max_risk, source, path, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name,
                    version = excluded.version,
                    max_risk = excluded.max_risk,
                    source = excluded.source,
                    path = excluded.path,
                    updated_at = excluded.updated_at
                """,
                (workflow_id, name, version, max_risk, source, path, now, now),
            )

    def list_workflows(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM workflows ORDER BY updated_at DESC").fetchall()
        return [dict(r) for r in rows]

    def record_run(
        self,
        *,
        run_id: str,
        workflow_id: str,
        status: str,
        dry_run: bool,
        journal_path: str,
        summary: dict[str, Any] | None = None,
        finished_at: str | None = None,
    ) -> None:
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO runs (run_id, workflow_id, status, dry_run, journal_path, started_at, finished_at, summary_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    status = excluded.status,
                    finished_at = excluded.finished_at,
                    summary_json = excluded.summary_json
                """,
                (
                    run_id,
                    workflow_id,
                    status,
                    1 if dry_run else 0,
                    journal_path,
                    now,
                    finished_at,
                    json.dumps(summary or {}, ensure_ascii=False),
                ),
            )

    def list_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM runs ORDER BY started_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["dry_run"] = bool(item["dry_run"])
            item["summary"] = json.loads(item.pop("summary_json"))
            result.append(item)
        return result

    def set_setting(self, key: str, value: Any) -> None:
        if any(bad in key.lower() for bad in _FORBIDDEN_SETTING_KEYS):
            raise SecretViolationError(
                f"Refusing to store secret-like setting '{key}' in SQLite. Use Windows Credential Manager."
            )
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO settings (key, value_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value_json = excluded.value_json,
                    updated_at = excluded.updated_at
                """,
                (key, json.dumps(value, ensure_ascii=False), utc_now_iso()),
            )

    def get_setting(self, key: str, default: Any = None) -> Any:
        with self._connect() as conn:
            row = conn.execute("SELECT value_json FROM settings WHERE key = ?", (key,)).fetchone()
        if row is None:
            return default
        return json.loads(row["value_json"])

    def upsert_trigger(self, record: dict[str, Any]) -> None:
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO triggers (
                    trigger_id, name, workflow_id, trigger_type, config_json, role_bindings_json,
                    enabled, dry_run, cooldown_s, last_fired_at, last_run_id, last_status,
                    last_reason, fire_count, state_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(trigger_id) DO UPDATE SET
                    name = excluded.name,
                    workflow_id = excluded.workflow_id,
                    trigger_type = excluded.trigger_type,
                    config_json = excluded.config_json,
                    role_bindings_json = excluded.role_bindings_json,
                    enabled = excluded.enabled,
                    dry_run = excluded.dry_run,
                    cooldown_s = excluded.cooldown_s,
                    last_fired_at = excluded.last_fired_at,
                    last_run_id = excluded.last_run_id,
                    last_status = excluded.last_status,
                    last_reason = excluded.last_reason,
                    fire_count = excluded.fire_count,
                    state_json = excluded.state_json,
                    updated_at = excluded.updated_at
                """,
                (
                    record["trigger_id"],
                    record["name"],
                    record["workflow_id"],
                    record["trigger_type"],
                    json.dumps(record.get("config", {}), ensure_ascii=False),
                    json.dumps(record.get("role_bindings", {}), ensure_ascii=False),
                    1 if record.get("enabled") else 0,
                    1 if record.get("dry_run", True) else 0,
                    int(record.get("cooldown_s", 60)),
                    record.get("last_fired_at"),
                    record.get("last_run_id"),
                    record.get("last_status"),
                    record.get("last_reason"),
                    int(record.get("fire_count", 0)),
                    json.dumps(record.get("state", {}), ensure_ascii=False),
                    record.get("created_at") or now,
                    now,
                ),
            )

    def _row_to_trigger(self, row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["enabled"] = bool(item["enabled"])
        item["dry_run"] = bool(item["dry_run"])
        item["config"] = json.loads(item.pop("config_json"))
        item["role_bindings"] = json.loads(item.pop("role_bindings_json"))
        item["state"] = json.loads(item.pop("state_json"))
        return item

    def list_triggers(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM triggers ORDER BY created_at DESC").fetchall()
        return [self._row_to_trigger(r) for r in rows]

    def get_trigger(self, trigger_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM triggers WHERE trigger_id = ?", (trigger_id,)).fetchone()
        return self._row_to_trigger(row) if row else None

    def delete_trigger(self, trigger_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM triggers WHERE trigger_id = ?", (trigger_id,))
