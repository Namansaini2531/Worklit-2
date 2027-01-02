"""Safe Trigger -> Action engine (manual, interval, daily, sandboxed file_watch).

Non-negotiable guarantees:
- New triggers default to enabled=False and dry_run=True.
- Watched folders and role bindings are validated strictly inside allowed_folders.
- Never runs shell hooks or bypasses approvals; every fired trigger goes through RunManager.
- Enforces cooldown and file deduplication so one event never triggers a run storm.
"""

from __future__ import annotations

import asyncio
import fnmatch
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .db import WorkletDB
from .journal import utc_now_iso
from .models import SandboxError, SchemaValidationError, WorkletError
from .runner import RunManager
from .sandbox import PathSandbox
from .security import is_sensitive_filename
from .workflow_store import WorkflowStore

SUPPORTED_TRIGGER_TYPES = frozenset({"manual", "interval", "daily", "file_watch"})
_DAILY_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_MIN_COOLDOWN_S = 15


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _validate_trigger_config(trigger_type: str, config: dict[str, Any], allowed_folders: list[str]) -> dict[str, Any]:
    if trigger_type == "manual":
        return {}

    if trigger_type == "interval":
        mins = config.get("every_minutes")
        if not isinstance(mins, (int, float)) or isinstance(mins, bool) or not (1 <= int(mins) <= 10080):
            raise SchemaValidationError("interval trigger requires every_minutes between 1 and 10080.")
        return {"every_minutes": int(mins)}

    if trigger_type == "daily":
        time_str = str(config.get("at_time", "")).strip()
        if not _DAILY_TIME_RE.match(time_str):
            raise SchemaValidationError("daily trigger requires at_time in 24-hour HH:MM format.")
        return {"at_time": time_str}

    if trigger_type == "file_watch":
        watch_folder = str(config.get("folder", "")).strip()
        if not watch_folder:
            raise SchemaValidationError("file_watch trigger requires a folder inside allowed folders.")
        if not allowed_folders:
            raise SandboxError("Configure at least one allowed folder in Settings before adding a file_watch trigger.")
        sandbox = PathSandbox([Path(f) for f in allowed_folders])
        resolved = sandbox.assert_allowed(Path(watch_folder).expanduser())
        pattern = str(config.get("pattern", "*")).strip() or "*"
        if "/" in pattern or "\\" in pattern or ".." in pattern:
            raise SchemaValidationError("file_watch pattern must be a filename glob without path separators.")
        raw_exts = config.get("extensions", [])
        exts = [str(e).lower() for e in raw_exts if isinstance(e, str) and e.startswith(".")] if isinstance(raw_exts, list) else []
        return {
            "folder": str(resolved),
            "pattern": pattern[:80],
            "extensions": exts[:20],
        }

    raise SchemaValidationError(f"Unsupported trigger_type: {trigger_type!r}")


def _snapshot_matching_files(config: dict[str, Any], allowed_folders: list[str]) -> dict[str, str]:
    """Return {realpath: 'size:mtime_ns'} for non-sensitive files matching a file_watch config."""
    if not allowed_folders:
        return {}
    sandbox = PathSandbox([Path(f) for f in allowed_folders])
    folder = sandbox.assert_allowed(Path(config["folder"]))
    if not folder.is_dir():
        return {}
    pattern = str(config.get("pattern", "*")).lower()
    exts = {str(e).lower() for e in config.get("extensions", [])}
    seen: dict[str, str] = {}
    for entry in folder.iterdir():
        try:
            if not entry.is_file() or is_sensitive_filename(entry):
                continue
            real = sandbox.assert_allowed(entry)
            if exts and real.suffix.lower() not in exts:
                continue
            if not fnmatch.fnmatch(real.name.lower(), pattern):
                continue
            st = real.stat()
            seen[str(real)] = f"{st.st_size}:{st.st_mtime_ns}"
        except (OSError, SandboxError):
            continue
    return seen


class TriggerEngine:
    """Persists, evaluates, and fires safe trigger -> workflow action rules."""

    def __init__(self, db: WorkletDB, store: WorkflowStore, runner: RunManager) -> None:
        self.db = db
        self.store = store
        self.runner = runner
        self._task: asyncio.Task[None] | None = None
        self._stop_event: asyncio.Event | None = None

    def create_trigger(
        self,
        *,
        name: str,
        workflow_id: str,
        trigger_type: str,
        config: dict[str, Any] | None = None,
        role_bindings: dict[str, str] | None = None,
        enabled: bool = False,
        dry_run: bool = True,
        cooldown_s: int = 60,
        allowed_folders: list[str] | None = None,
    ) -> dict[str, Any]:
        clean_name = name.strip()[:120]
        if not clean_name:
            raise SchemaValidationError("Trigger name cannot be empty.")
        ttype = trigger_type.strip().lower()
        if ttype not in SUPPORTED_TRIGGER_TYPES:
            raise SchemaValidationError(f"Unsupported trigger type: {trigger_type!r}")

        # Verify target workflow exists and is valid.
        wf = self.store.load(workflow_id)
        allowed = list(allowed_folders if allowed_folders is not None else self.db.get_setting("allowed_folders", []))
        validated_config = _validate_trigger_config(ttype, config or {}, allowed)

        bindings: dict[str, str] = {}
        raw_bindings = role_bindings or {}
        if allowed:
            sandbox = PathSandbox([Path(f) for f in allowed])
            for role, spec in wf["roles"].items():
                target = str(raw_bindings.get(role) or allowed[0]).strip()
                bindings[role] = str(sandbox.assert_allowed(Path(target).expanduser()))
        elif raw_bindings:
            raise SandboxError("Configure at least one allowed folder before binding trigger folders.")

        initial_state: dict[str, Any] = {}
        if ttype == "file_watch":
            # Baseline existing files so enabling a watcher only reacts to NEW files!
            initial_state["seen_files"] = _snapshot_matching_files(validated_config, allowed)

        record: dict[str, Any] = {
            "trigger_id": f"trg-{uuid.uuid4().hex[:8]}",
            "name": clean_name,
            "workflow_id": workflow_id,
            "trigger_type": ttype,
            "config": validated_config,
            "role_bindings": bindings,
            "enabled": bool(enabled),
            "dry_run": bool(dry_run),
            "cooldown_s": max(_MIN_COOLDOWN_S, int(cooldown_s)),
            "last_fired_at": None,
            "last_run_id": None,
            "last_status": "idle",
            "last_reason": "Created (paused by default)." if not enabled else "Active and waiting for trigger.",
            "fire_count": 0,
            "state": initial_state,
            "created_at": utc_now_iso(),
        }
        self.db.upsert_trigger(record)
        return self.db.get_trigger(record["trigger_id"]) or record

    def list_triggers(self) -> list[dict[str, Any]]:
        return self.db.list_triggers()

    def set_enabled(self, trigger_id: str, enabled: bool) -> dict[str, Any]:
        rec = self.db.get_trigger(trigger_id)
        if rec is None:
            raise WorkletError(f"Trigger not found: {trigger_id!r}")
        rec["enabled"] = bool(enabled)
        if enabled and rec["trigger_type"] == "file_watch":
            # Refresh baseline when re-enabling so stale files don't burst-fire.
            allowed = list(self.db.get_setting("allowed_folders", []))
            rec["state"] = {"seen_files": _snapshot_matching_files(rec["config"], allowed)}
        rec["last_reason"] = "Enabled — waiting for next condition." if enabled else "Paused by user."
        self.db.upsert_trigger(rec)
        return self.db.get_trigger(trigger_id) or rec

    def delete_trigger(self, trigger_id: str) -> None:
        self.db.delete_trigger(trigger_id)

    async def fire_trigger(
        self,
        trigger_id: str,
        *,
        reason: str = "Manual test fire",
        now: datetime | None = None,
    ) -> dict[str, Any]:
        rec = self.db.get_trigger(trigger_id)
        if rec is None:
            raise WorkletError(f"Trigger not found: {trigger_id!r}")
        wf = self.store.load(rec["workflow_id"])
        allowed = list(self.db.get_setting("allowed_folders", []))
        if not allowed:
            raise SandboxError("Configure at least one allowed folder in Settings before firing a trigger.")

        run_rec = await self.runner.start_run(
            wf,
            allowed_roots=allowed,
            role_bindings=rec["role_bindings"],
            dry_run=bool(rec["dry_run"]),
        )
        fired_at = (now or datetime.now(timezone.utc)).isoformat(timespec="milliseconds")
        rec["last_fired_at"] = fired_at
        rec["last_run_id"] = run_rec.run_id
        rec["last_status"] = run_rec.status
        rec["last_reason"] = reason
        rec["fire_count"] = int(rec.get("fire_count", 0)) + 1
        self.db.upsert_trigger(rec)
        return {"trigger": self.db.get_trigger(trigger_id), "run": run_rec.to_public_dict()}

    def _cooldown_ready(self, rec: dict[str, Any], now_utc: datetime) -> bool:
        last_dt = _parse_iso(rec.get("last_fired_at"))
        if last_dt is None:
            return True
        return (now_utc - last_dt).total_seconds() >= int(rec.get("cooldown_s", 60))

    async def evaluate_once(self, *, now: datetime | None = None) -> list[dict[str, Any]]:
        """Evaluate all enabled triggers once (deterministic & directly unit-testable)."""
        now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        now_local = now_utc.astimezone()
        allowed = list(self.db.get_setting("allowed_folders", []))
        fired: list[dict[str, Any]] = []

        for rec in self.db.list_triggers():
            if not rec.get("enabled"):
                continue
            if not self._cooldown_ready(rec, now_utc):
                continue

            ttype = rec["trigger_type"]
            config = rec["config"]
            should_fire = False
            reason = ""

            if ttype == "interval":
                every_s = int(config.get("every_minutes", 60)) * 60
                anchor = _parse_iso(rec.get("last_fired_at")) or _parse_iso(rec.get("created_at")) or now_utc
                if (now_utc - anchor).total_seconds() >= every_s:
                    should_fire = True
                    reason = f"Interval elapsed ({config['every_minutes']} min)."

            elif ttype == "daily":
                at_time = str(config.get("at_time", ""))
                today_key = now_local.strftime("%Y-%m-%d")
                if now_local.strftime("%H:%M") == at_time and rec.get("state", {}).get("last_daily_date") != today_key:
                    state = dict(rec.get("state", {}))
                    state["last_daily_date"] = today_key
                    rec["state"] = state
                    self.db.upsert_trigger(rec)
                    should_fire = True
                    reason = f"Daily schedule reached ({at_time})."

            elif ttype == "file_watch":
                try:
                    current_files = _snapshot_matching_files(config, allowed)
                except SandboxError:
                    continue
                prev_seen: dict[str, str] = dict(rec.get("state", {}).get("seen_files", {}))
                new_or_changed = [
                    path for path, sig in current_files.items() if prev_seen.get(path) != sig
                ]
                rec["state"] = {"seen_files": current_files}
                self.db.upsert_trigger(rec)
                if new_or_changed:
                    first_name = Path(new_or_changed[0]).name
                    should_fire = True
                    reason = f"New/changed file detected: {first_name} ({len(new_or_changed)} item(s))."

            if should_fire:
                try:
                    result = await self.fire_trigger(rec["trigger_id"], reason=reason, now=now_utc)
                    fired.append(result)
                except (SandboxError, WorkletError) as exc:
                    rec_err = self.db.get_trigger(rec["trigger_id"])
                    if rec_err:
                        rec_err["last_status"] = "failed"
                        rec_err["last_reason"] = str(exc)[:240]
                        self.db.upsert_trigger(rec_err)

        return fired

    async def _loop(self, poll_seconds: float) -> None:
        assert self._stop_event is not None
        while not self._stop_event.is_set():
            try:
                await self.evaluate_once()
            except Exception:
                pass
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=poll_seconds)
            except asyncio.TimeoutError:
                continue

    def start_background(self, poll_seconds: float = 5.0) -> None:
        if self._task is not None and not self._task.done():
            return
        self._stop_event = asyncio.Event()
        self._task = asyncio.create_task(self._loop(poll_seconds))

    async def stop_background(self) -> None:
        if self._stop_event is not None:
            self._stop_event.set()
        if self._task is not None:
            try:
                await asyncio.wait_for(self._task, timeout=2.0)
            except (asyncio.TimeoutError, asyncio.CancelledError):
                self._task.cancel()
            self._task = None
