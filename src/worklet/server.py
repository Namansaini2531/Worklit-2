"""Worklet FastAPI server bound to 127.0.0.1 with per-launch token, Origin checks, WebSocket, and SPA serving."""

from __future__ import annotations

import asyncio
import html
import shutil
import subprocess
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect, status
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask

from .auth import allowed_origins_for_port, generate_launch_token, is_origin_allowed, verify_token
from .catalogue import compute_risk_summary, export_catalogue_metadata, validate_and_compile_workflow
from .config import APP_NAME, APP_VERSION, DEFAULT_HOST, DEFAULT_PORT, ENGINE_NAME, PACKAGE_EXT, SUPPORTED_PACKAGE_EXTS, WorkletPaths, get_project_root
from .context import collect_system_profile, detect_installed_browsers, index_allowed_folders, rank_folder_candidates, resolve_browser_launch_spec
from .credentials import ALLOWED_PROVIDERS, CredentialStore
from .db import WorkletDB
from .demo_data import generate_demo_workspace
from .editor import apply_manual_edit
from .journal import RunJournal, format_log_lines
from .model_adapter import (
    ALL_PROVIDERS,
    DEFAULT_MODELS,
    LOCAL_PROVIDERS,
    ModelAdapter,
    RoutingModelAdapter,
    build_model_adapter,
)
from .models import (
    CredentialStoreError,
    ModelError,
    SandboxError,
    SchemaValidationError,
    SecretViolationError,
    WorkflowNotFoundError,
    WorkletError,
)
from .packager import (
    MAX_TOTAL_BYTES,
    PackageError,
    cancel_import_stage,
    commit_import_kitbag,
    export_kitbag,
    stage_import_kitbag,
)
from .planner import describe_workflow_plain, draft_workflow, edit_workflow_with_model
from .runner import RunManager
from .speech import MAX_AUDIO_BYTES, transcribe_audio
from .templates import get_template, list_templates
from .triggers import TriggerEngine
from .workflow_store import WorkflowStore

ALLOWED_BROWSER_MODES = frozenset({"auto", "hidden", "visible"})
ALLOWED_DEFAULT_BROWSERS = frozenset({"auto", "msedge", "chrome", "brave"})
ALLOWED_LANGUAGES = frozenset({"en", "hi", "mr"})


def _safe_has_key(cred_store: CredentialStore, provider: str) -> bool:
    try:
        return cred_store.has_api_key(provider)
    except CredentialStoreError:
        return False


def create_app(
    *,
    data_dir: str | None = None,
    port: int = DEFAULT_PORT,
    launch_token: str | None = None,
    extra_origins: tuple[str, ...] = (),
    credentials: CredentialStore | None = None,
    model_adapter_override: ModelAdapter | None = None,
    frontend_dist: Path | None = None,
) -> FastAPI:
    """Create a Worklet FastAPI application with strict loopback security."""
    paths = WorkletPaths.from_root(data_dir).ensure_dirs()
    db = WorkletDB(paths.db_path)
    cred_store = credentials or CredentialStore()
    store = WorkflowStore(paths, db)
    runner = RunManager(paths, db, store=store)
    trigger_engine = TriggerEngine(db, store, runner)
    token = launch_token or generate_launch_token()
    allowed_origins = allowed_origins_for_port(port, extra_origins=extra_origins)
    dist_dir = Path(frontend_dist) if frontend_dist is not None else (get_project_root() / "frontend" / "dist")

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        trigger_engine.start_background(poll_seconds=5.0)
        try:
            yield
        finally:
            await trigger_engine.stop_background()

    app = FastAPI(title=APP_NAME, version=APP_VERSION, docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.paths = paths
    app.state.db = db
    app.state.store = store
    app.state.runner = runner
    app.state.trigger_engine = trigger_engine
    app.state.credentials = cred_store
    app.state.launch_token = token
    app.state.allowed_origins = allowed_origins

    @app.middleware("http")
    async def check_origin_and_headers(request: Request, call_next: Any) -> Any:
        origin = request.headers.get("origin")
        if not is_origin_allowed(origin, allowed_origins):
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={"error": "Origin not allowed."},
            )
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Content-Security-Policy", "frame-ancestors 'none'")
        return response

    def require_token(x_worklet_token: str | None = Header(default=None)) -> None:
        if not verify_token(app.state.launch_token, x_worklet_token):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing or invalid X-Worklet-Token.",
            )

    def _validate_model_routes(raw_routes: Any) -> list[dict[str, str]]:
        if not isinstance(raw_routes, list) or len(raw_routes) == 0:
            raise HTTPException(status_code=422, detail="model_routes must be a non-empty list.")
        if len(raw_routes) > 12:
            raise HTTPException(status_code=422, detail="At most 12 model routes are allowed.")
        cleaned: list[dict[str, str]] = []
        for idx, item in enumerate(raw_routes):
            if not isinstance(item, dict):
                raise HTTPException(status_code=422, detail=f"model_routes[{idx}] must be an object.")
            prov = str(item.get("provider", "")).lower().strip()
            if prov not in ALL_PROVIDERS:
                raise HTTPException(status_code=422, detail=f"Unsupported provider in model_routes[{idx}]: {prov!r}")
            model_name = str(item.get("model", "")).strip()[:120]
            if not model_name:
                raise HTTPException(status_code=422, detail=f"model_routes[{idx}] is missing a model name.")
            base_url = str(item.get("base_url", "")).strip()[:240]
            cleaned.append({"provider": prov, "model": model_name, "base_url": base_url})
        return cleaned

    def _current_routes() -> list[dict[str, str]]:
        saved = db.get_setting("model_routes")
        if isinstance(saved, list) and saved:
            return saved
        prov = str(db.get_setting("provider", "gemini"))
        model_name = str(db.get_setting("model", DEFAULT_MODELS.get(prov, "")))
        base_url = str(db.get_setting("base_url", ""))
        return [{"provider": prov, "model": model_name, "base_url": base_url}]

    def _resolve_adapter(payload: dict[str, Any]) -> ModelAdapter:
        if model_adapter_override is not None:
            return model_adapter_override
        local_only = bool(db.get_setting("local_only", False))
        # Explicit single-provider call (e.g. Test connection / single route probe).
        if payload.get("provider"):
            return build_model_adapter(
                str(payload["provider"]),
                model=payload.get("model"),
                base_url=payload.get("base_url"),
                local_only=local_only,
                credentials=cred_store,
            )
        return RoutingModelAdapter(
            _current_routes(),
            local_only=local_only,
            credentials=cred_store,
        )

    def _load_settings() -> dict[str, Any]:
        routes = _current_routes()
        primary = routes[0]
        return {
            "provider": primary["provider"],
            "model": primary["model"],
            "base_url": primary.get("base_url", ""),
            "model_routes": routes,
            "allowed_folders": list(db.get_setting("allowed_folders", [])),
            "default_browser": str(db.get_setting("default_browser", "auto")),
            "browser_mode": str(db.get_setting("browser_mode", "auto")),
            "language": str(db.get_setting("language", "en")),
            "local_only": bool(db.get_setting("local_only", False)),
        }

    # --- Health & metadata ---

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "app": APP_NAME, "engine": ENGINE_NAME}

    @app.get("/api/catalogue", dependencies=[Depends(require_token)])
    def get_catalogue() -> dict[str, Any]:
        return {"steps": export_catalogue_metadata()}

    # --- Gallery / templates ---

    @app.get("/api/templates", dependencies=[Depends(require_token)])
    def api_list_templates() -> dict[str, Any]:
        return {"templates": list_templates()}

    @app.get("/api/templates/{template_id}", dependencies=[Depends(require_token)])
    def api_get_template(template_id: str) -> dict[str, Any]:
        try:
            wf = get_template(template_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {
            "workflow": wf,
            "risk_summary": compute_risk_summary(wf),
            "plan_en": describe_workflow_plain(wf, language="en"),
            "plan_hi": describe_workflow_plain(wf, language="hi"),
            "plan_mr": describe_workflow_plain(wf, language="mr"),
        }

    @app.post("/api/gallery/install/{template_id}", dependencies=[Depends(require_token)])
    def api_install_template(template_id: str) -> dict[str, Any]:
        try:
            wf = get_template(template_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        saved = store.save(wf, source="template")
        return {"installed": True, "workflow": saved, "risk_summary": compute_risk_summary(saved)}

    # --- Workflows & planner ---

    @app.post("/api/workflows/validate", dependencies=[Depends(require_token)])
    def validate_workflow(payload: dict[str, Any]) -> dict[str, Any]:
        raw = payload.get("workflow", payload)
        is_draft = bool(payload.get("is_model_draft", False))
        try:
            compiled = validate_and_compile_workflow(raw, is_model_draft=is_draft)
        except (SchemaValidationError, SecretViolationError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"valid": True, "workflow": compiled, "risk_summary": compute_risk_summary(compiled)}

    @app.post("/api/workflows/plan", dependencies=[Depends(require_token)])
    def api_plan_workflow(payload: dict[str, Any]) -> dict[str, Any]:
        request_text = str(payload.get("prompt", ""))
        language = str(payload.get("language") or db.get_setting("language") or "en")
        available_roles = payload.get("available_roles")
        try:
            adapter = _resolve_adapter(payload)
            result = draft_workflow(
                adapter,
                request_text,
                language=language,
                available_roles=available_roles if isinstance(available_roles, list) else None,
            )
        except SchemaValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except ModelError as exc:
            raise HTTPException(
                status_code=503,
                detail={"message_en": exc.message_en, "message_hi": exc.message_hi},
            ) from exc
        return result.to_dict()

    @app.get("/api/workflows", dependencies=[Depends(require_token)])
    def api_list_workflows() -> dict[str, Any]:
        return {"workflows": store.list_all()}

    @app.post("/api/workflows", dependencies=[Depends(require_token)])
    def api_save_workflow(payload: dict[str, Any]) -> dict[str, Any]:
        raw = payload.get("workflow", payload)
        try:
            saved = store.save(raw, is_model_draft=bool(payload.get("is_model_draft", False)))
        except (SchemaValidationError, SecretViolationError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"workflow": saved, "risk_summary": compute_risk_summary(saved)}

    @app.get("/api/workflows/{workflow_id}", dependencies=[Depends(require_token)])
    def api_get_workflow(workflow_id: str) -> dict[str, Any]:
        try:
            wf = store.load(workflow_id)
        except WorkflowNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except SchemaValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {
            "workflow": wf,
            "risk_summary": compute_risk_summary(wf),
            "plan_en": describe_workflow_plain(wf, language="en"),
            "plan_hi": describe_workflow_plain(wf, language="hi"),
            "plan_mr": describe_workflow_plain(wf, language="mr"),
        }

    @app.delete("/api/workflows/{workflow_id}", dependencies=[Depends(require_token)])
    def api_delete_workflow(workflow_id: str) -> dict[str, Any]:
        try:
            store.delete(workflow_id)
        except SchemaValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"deleted": workflow_id}

    @app.post("/api/workflows/{workflow_id}/chat-edit", dependencies=[Depends(require_token)])
    def api_chat_edit_workflow(workflow_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        instruction = str(payload.get("instruction", ""))
        language = str(payload.get("language") or db.get_setting("language") or "en")
        try:
            current = store.load(workflow_id)
            adapter = _resolve_adapter(payload)
            result = edit_workflow_with_model(adapter, current, instruction, language=language)
        except WorkflowNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except SchemaValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except ModelError as exc:
            raise HTTPException(
                status_code=503,
                detail={"message_en": exc.message_en, "message_hi": exc.message_hi},
            ) from exc
        return result.to_dict()

    @app.post("/api/workflows/{workflow_id}/manual-edit", dependencies=[Depends(require_token)])
    def api_manual_edit_workflow(workflow_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            current = store.load(workflow_id)
            updated, diff = apply_manual_edit(current, payload)
            if payload.get("save", False):
                updated = store.save(updated, source="manual")
        except WorkflowNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (SchemaValidationError, SecretViolationError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {
            "workflow": updated,
            "diff": diff,
            "risk_summary": compute_risk_summary(updated),
            "plan_en": describe_workflow_plain(updated, language="en"),
            "plan_hi": describe_workflow_plain(updated, language="hi"),
            "plan_mr": describe_workflow_plain(updated, language="mr"),
        }

    # --- Settings & providers (zero secrets stored or returned) ---

    @app.get("/api/settings", dependencies=[Depends(require_token)])
    def api_get_settings() -> dict[str, Any]:
        return _load_settings()

    @app.post("/api/settings", dependencies=[Depends(require_token)])
    def api_update_settings(payload: dict[str, Any]) -> dict[str, Any]:
        if "model_routes" in payload:
            routes = _validate_model_routes(payload["model_routes"])
            db.set_setting("model_routes", routes)
            db.set_setting("provider", routes[0]["provider"])
            db.set_setting("model", routes[0]["model"])
            db.set_setting("base_url", routes[0].get("base_url", ""))
        else:
            changed_primary = False
            if "provider" in payload:
                prov = str(payload["provider"]).lower().strip()
                if prov not in ALL_PROVIDERS:
                    raise HTTPException(status_code=422, detail=f"Unsupported provider: {prov!r}")
                db.set_setting("provider", prov)
                changed_primary = True
            if "model" in payload:
                db.set_setting("model", str(payload["model"]).strip()[:120])
                changed_primary = True
            if "base_url" in payload:
                db.set_setting("base_url", str(payload["base_url"]).strip()[:240])
                changed_primary = True
            if changed_primary:
                existing = _current_routes()
                prov_now = str(db.get_setting("provider", existing[0]["provider"]))
                model_now = str(db.get_setting("model", existing[0]["model"]))
                base_now = str(db.get_setting("base_url", existing[0].get("base_url", "")))
                existing[0] = {"provider": prov_now, "model": model_now, "base_url": base_now}
                db.set_setting("model_routes", existing)
        if "allowed_folders" in payload:
            folders = payload["allowed_folders"]
            if not isinstance(folders, list):
                raise HTTPException(status_code=422, detail="allowed_folders must be a list.")
            cleaned = [str(Path(f).expanduser()) for f in folders if str(f).strip()]
            db.set_setting("allowed_folders", cleaned)
        if "default_browser" in payload:
            chosen = str(payload["default_browser"]).lower().strip()
            if chosen not in ALLOWED_DEFAULT_BROWSERS:
                raise HTTPException(status_code=422, detail=f"Invalid default_browser: {chosen!r}")
            db.set_setting("default_browser", chosen)
        if "browser_mode" in payload:
            mode = str(payload["browser_mode"]).lower().strip()
            if mode not in ALLOWED_BROWSER_MODES:
                raise HTTPException(status_code=422, detail=f"Invalid browser_mode: {mode!r}")
            db.set_setting("browser_mode", mode)
        if "language" in payload:
            lang = str(payload["language"]).lower().strip()
            if lang not in ALLOWED_LANGUAGES:
                raise HTTPException(status_code=422, detail=f"Invalid language: {lang!r}")
            db.set_setting("language", lang)
        if "local_only" in payload:
            db.set_setting("local_only", bool(payload["local_only"]))
        return _load_settings()

    @app.post("/api/browser/open-profile", dependencies=[Depends(require_token)])
    def api_open_browser_profile(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Open the selected browser normally using Worklet's dedicated persistent profile so the user can sign in once."""
        choice = str(db.get_setting("default_browser", "auto")).lower().strip()
        browser_id, browser_name, _extra = resolve_browser_launch_spec(choice)
        installed = {b["id"]: b for b in detect_installed_browsers() if b.get("playwright_supported")}
        info = installed.get(browser_id)
        if info is None:
            raise HTTPException(
                status_code=404,
                detail=f"Selected browser '{browser_name}' was not found on this PC. Choose another browser in Settings.",
            )
        profile_dir = paths.profiles / browser_id
        profile_dir.mkdir(parents=True, exist_ok=True)
        args = [info["path"], f"--user-data-dir={profile_dir}", "--no-first-run"]
        raw_url = str((payload or {}).get("url") or "").strip()
        if raw_url.startswith(("https://", "http://127.0.0.1")):
            args.append(raw_url)
        try:
            subprocess.Popen(args, close_fds=True)
        except OSError as exc:
            raise HTTPException(status_code=500, detail=f"Could not launch {browser_name}: {exc}") from exc
        return {
            "opened": True,
            "browser_id": browser_id,
            "browser_name": browser_name,
            "profile_dir": str(profile_dir),
        }

    @app.get("/api/providers/status", dependencies=[Depends(require_token)])
    def api_providers_status() -> dict[str, Any]:
        statuses = []
        for provider in sorted(ALL_PROVIDERS):
            statuses.append(
                {
                    "provider": provider,
                    "is_local": provider in LOCAL_PROVIDERS,
                    "default_model": DEFAULT_MODELS[provider],
                    "has_api_key": (
                        True if provider in LOCAL_PROVIDERS else _safe_has_key(cred_store, provider)
                    ),
                }
            )
        return {"providers": statuses, "local_only": bool(db.get_setting("local_only", False))}

    @app.post("/api/providers/key", dependencies=[Depends(require_token)])
    def api_set_provider_key(payload: dict[str, Any]) -> dict[str, Any]:
        provider = str(payload.get("provider", "")).lower().strip()
        api_key = str(payload.get("api_key", ""))
        if provider not in ALLOWED_PROVIDERS or provider in LOCAL_PROVIDERS:
            raise HTTPException(status_code=422, detail="Select a supported cloud provider.")
        try:
            cred_store.set_api_key(provider, api_key)
        except CredentialStoreError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return {"saved": True, "provider": provider}

    @app.post("/api/providers/models", dependencies=[Depends(require_token)])
    def api_list_provider_models(payload: dict[str, Any]) -> dict[str, Any]:
        provider = str(payload.get("provider") or db.get_setting("provider") or "gemini").lower().strip()
        base_url = payload.get("base_url")
        local_only = bool(db.get_setting("local_only", False))
        try:
            adapter = build_model_adapter(
                provider,
                base_url=str(base_url) if base_url else None,
                local_only=local_only,
                credentials=cred_store,
            )
            return adapter.list_models().to_dict()
        except ModelError as exc:
            return {
                "ok": False,
                "provider": provider,
                "models": [],
                "latency_ms": 0,
                "message_en": exc.message_en,
                "message_hi": exc.message_hi,
            }

    @app.post("/api/providers/test", dependencies=[Depends(require_token)])
    def api_test_provider(payload: dict[str, Any]) -> dict[str, Any]:
        try:
            adapter = _resolve_adapter(payload)
            return adapter.test_connection().to_dict()
        except ModelError as exc:
            return {
                "ok": False,
                "provider": str(payload.get("provider", "")),
                "model": str(payload.get("model", "")),
                "latency_ms": 0,
                "message_en": exc.message_en,
                "message_hi": exc.message_hi,
            }

    @app.post("/api/speech/transcribe", dependencies=[Depends(require_token)])
    async def api_transcribe_speech(
        audio: UploadFile = File(...),
        language: str = Form("en"),
    ) -> dict[str, str]:
        lang = language.lower().strip()
        if lang not in ALLOWED_LANGUAGES:
            lang = str(db.get_setting("language", "en"))
        data = await audio.read(MAX_AUDIO_BYTES + 1)
        if len(data) > MAX_AUDIO_BYTES:
            raise HTTPException(status_code=413, detail="Audio recording is too large (max 10 MB).")
        try:
            result = transcribe_audio(
                data,
                mime_type=audio.content_type or "audio/webm",
                language=lang,
                routes=_current_routes(),
                credentials=cred_store,
                local_only=bool(db.get_setting("local_only", False)),
            )
            return result.to_dict()
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except ModelError as exc:
            raise HTTPException(
                status_code=503,
                detail={"message_en": exc.message_en, "message_hi": exc.message_hi},
            ) from exc

    # --- .worklet (and legacy .kitbag) export & two-stage verified import ---

    @app.get("/api/packages/export/{workflow_id}", dependencies=[Depends(require_token)])
    def api_export_package(workflow_id: str) -> FileResponse:
        try:
            wf = store.load(workflow_id)
            out_file = paths.temp / f"export-{uuid.uuid4().hex[:8]}-{wf['id']}{PACKAGE_EXT}"
            export_kitbag(wf, out_file)
        except WorkflowNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (PackageError, SchemaValidationError, SecretViolationError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        def _cleanup() -> None:
            out_file.unlink(missing_ok=True)

        return FileResponse(
            path=str(out_file),
            media_type="application/zip",
            filename=f"{wf['id']}{PACKAGE_EXT}",
            background=BackgroundTask(_cleanup),
        )

    @app.post("/api/packages/import/stage", dependencies=[Depends(require_token)])
    async def api_stage_import(file: UploadFile = File(...)) -> dict[str, Any]:
        filename = (file.filename or "").lower()
        if not filename.endswith(SUPPORTED_PACKAGE_EXTS):
            raise HTTPException(status_code=422, detail="Only .worklet or .kitbag package files are accepted.")
        suffix = ".worklet" if filename.endswith(".worklet") else ".kitbag"
        tmp_upload = paths.temp / f"upload-{uuid.uuid4().hex[:10]}{suffix}"
        total = 0
        try:
            with tmp_upload.open("wb") as fh:
                while chunk := await file.read(65536):
                    total += len(chunk)
                    if total > MAX_TOTAL_BYTES:
                        raise PackageError("Uploaded .kitbag archive exceeds maximum allowed size.")
                    fh.write(chunk)
            staged = stage_import_kitbag(tmp_upload, paths)
            allowed = list(db.get_setting("allowed_folders", []))
            local_only = bool(db.get_setting("local_only", False))
            return staged.to_review_dict(allowed_folders=allowed, local_only=local_only)
        except (PackageError, SchemaValidationError, SecretViolationError, WorkletError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        finally:
            tmp_upload.unlink(missing_ok=True)

    @app.post("/api/packages/import/commit", dependencies=[Depends(require_token)])
    def api_commit_import(payload: dict[str, Any]) -> dict[str, Any]:
        stage_id = str(payload.get("stage_id", ""))
        accepted = bool(payload.get("accepted", False))
        bindings = payload.get("role_bindings")
        try:
            saved = commit_import_kitbag(
                stage_id,
                paths,
                db,
                accepted=accepted,
                role_bindings=bindings if isinstance(bindings, dict) else None,
            )
        except PackageError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"installed": True, "workflow": saved, "risk_summary": compute_risk_summary(saved)}

    @app.post("/api/packages/import/cancel", dependencies=[Depends(require_token)])
    def api_cancel_import(payload: dict[str, Any]) -> dict[str, Any]:
        stage_id = str(payload.get("stage_id", ""))
        try:
            cancel_import_stage(stage_id, paths)
        except PackageError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"cancelled": True}

    # --- Context discovery, dynamic folder resolution, and synthetic demo data ---

    @app.get("/api/context/profile", dependencies=[Depends(require_token)])
    def api_context_profile() -> dict[str, Any]:
        return collect_system_profile()

    @app.post("/api/context/index", dependencies=[Depends(require_token)])
    def api_context_index(payload: dict[str, Any]) -> dict[str, Any]:
        folders = payload.get("allowed_folders")
        if folders is None:
            folders = db.get_setting("allowed_folders", [])
        try:
            items = index_allowed_folders(folders)
        except SandboxError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"count": len(items), "files": items}

    @app.post("/api/context/resolve-folder", dependencies=[Depends(require_token)])
    def api_resolve_folder(payload: dict[str, Any]) -> dict[str, Any]:
        folders = payload.get("allowed_folders")
        if folders is None:
            folders = db.get_setting("allowed_folders", [])
        role_name = str(payload.get("role_name", "lab_folder"))
        hints = payload.get("hints") if isinstance(payload.get("hints"), list) else []
        exts = payload.get("extensions") if isinstance(payload.get("extensions"), list) else None
        try:
            return rank_folder_candidates(
                folders,
                role_name=role_name,
                hints=[str(h) for h in hints],
                expected_extensions=[str(e) for e in exts] if exts else None,
            )
        except SandboxError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/context/adapt-workflow", dependencies=[Depends(require_token)])
    def api_adapt_workflow(payload: dict[str, Any]) -> dict[str, Any]:
        from .machine_adapter import adapt_workflow_for_machine

        wf_raw = payload.get("workflow")
        if wf_raw is None and payload.get("workflow_id"):
            try:
                wf_raw = store.load(str(payload["workflow_id"]))
            except WorkflowNotFoundError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
        if wf_raw is None:
            raise HTTPException(status_code=422, detail="Provide 'workflow_id' or 'workflow'.")
        try:
            compiled = validate_and_compile_workflow(wf_raw, is_model_draft=False)
        except (SchemaValidationError, SecretViolationError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        allowed = payload.get("allowed_folders")
        if allowed is None:
            allowed = list(db.get_setting("allowed_folders", []))
        return adapt_workflow_for_machine(
            compiled,
            allowed_folders=allowed,
            local_only=bool(db.get_setting("local_only", False)),
        )

    @app.post("/api/demo/generate", dependencies=[Depends(require_token)])
    def api_generate_demo(payload: dict[str, Any]) -> dict[str, Any]:
        target_dir = str(payload.get("target_dir", "")).strip()
        if not target_dir:
            raise HTTPException(status_code=422, detail="Provide 'target_dir'.")
        allowed = list(db.get_setting("allowed_folders", []))
        renamed = bool(payload.get("renamed_lab_folder", False))
        try:
            return generate_demo_workspace(
                target_dir,
                allowed_roots=allowed if allowed else None,
                renamed_lab_folder=renamed,
            )
        except SandboxError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    # --- Trigger & action workflows ---

    @app.get("/api/triggers", dependencies=[Depends(require_token)])
    def api_list_triggers() -> dict[str, Any]:
        return {"triggers": trigger_engine.list_triggers()}

    @app.post("/api/triggers", dependencies=[Depends(require_token)])
    def api_create_trigger(payload: dict[str, Any]) -> dict[str, Any]:
        try:
            created = trigger_engine.create_trigger(
                name=str(payload.get("name", "")),
                workflow_id=str(payload.get("workflow_id", "")),
                trigger_type=str(payload.get("trigger_type", "manual")),
                config=payload.get("config") if isinstance(payload.get("config"), dict) else {},
                role_bindings=payload.get("role_bindings") if isinstance(payload.get("role_bindings"), dict) else None,
                enabled=bool(payload.get("enabled", False)),
                dry_run=bool(payload.get("dry_run", True)),
                cooldown_s=int(payload.get("cooldown_s", 60)),
            )
        except (WorkflowNotFoundError, SchemaValidationError, SandboxError, WorkletError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"trigger": created}

    @app.post("/api/triggers/{trigger_id}/toggle", dependencies=[Depends(require_token)])
    def api_toggle_trigger(trigger_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            updated = trigger_engine.set_enabled(trigger_id, bool(payload.get("enabled", False)))
        except WorkletError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"trigger": updated}

    @app.post("/api/triggers/{trigger_id}/fire", dependencies=[Depends(require_token)])
    async def api_fire_trigger(trigger_id: str) -> dict[str, Any]:
        try:
            return await trigger_engine.fire_trigger(trigger_id, reason="Manual fire from Triggers view.")
        except (WorkflowNotFoundError, SandboxError, WorkletError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.delete("/api/triggers/{trigger_id}", dependencies=[Depends(require_token)])
    def api_delete_trigger(trigger_id: str) -> dict[str, Any]:
        trigger_engine.delete_trigger(trigger_id)
        return {"deleted": trigger_id}

    # --- Maintenance ---

    @app.post("/api/maintenance/clear-logs", dependencies=[Depends(require_token)])
    def api_clear_logs() -> dict[str, Any]:
        removed = 0
        for p in paths.logs.iterdir():
            if p.is_file():
                p.unlink()
                removed += 1
        return {"cleared_files": removed}

    @app.post("/api/maintenance/empty-trash", dependencies=[Depends(require_token)])
    def api_empty_trash() -> dict[str, Any]:
        removed = 0
        for p in paths.trash.iterdir():
            if p.is_file():
                p.unlink()
                removed += 1
            elif p.is_dir():
                shutil.rmtree(p)
                removed += 1
        return {"removed_items": removed}

    # --- Runs, approvals, undo, and live WebSocket progress ---

    @app.get("/api/runs", dependencies=[Depends(require_token)])
    def list_runs() -> dict[str, Any]:
        return {"runs": db.list_runs()}

    @app.post("/api/runs/start", dependencies=[Depends(require_token)])
    async def api_start_run(payload: dict[str, Any]) -> dict[str, Any]:
        wf_raw = payload.get("workflow")
        if wf_raw is None and payload.get("workflow_id"):
            try:
                wf_raw = store.load(str(payload["workflow_id"]))
            except WorkflowNotFoundError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
        if wf_raw is None:
            raise HTTPException(status_code=422, detail="Provide 'workflow_id' or 'workflow'.")

        allowed_folders = payload.get("allowed_folders")
        if allowed_folders is None:
            allowed_folders = db.get_setting("allowed_folders", [])
        role_bindings = payload.get("role_bindings") or {}
        dry_run = bool(payload.get("dry_run", False))
        roll_no = str(payload.get("roll_no", "CS2027-001")).strip()[:40]

        adapter = None
        try:
            needs_model = any(
                s.get("type") in {"classify", "summarise"} for s in wf_raw.get("steps", [])
            )
            if needs_model and not dry_run:
                adapter = _resolve_adapter(payload)
        except ModelError:
            adapter = None  # Runner will emit a clean bilingual error when hitting the model step.

        try:
            record = await runner.start_run(
                wf_raw,
                allowed_roots=allowed_folders,
                role_bindings=role_bindings,
                dry_run=dry_run,
                model_adapter=adapter,
                roll_no=roll_no,
            )
        except (SchemaValidationError, SandboxError, SecretViolationError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return record.to_public_dict()

    @app.get("/api/runs/{run_id}", dependencies=[Depends(require_token)])
    def api_get_run(run_id: str) -> dict[str, Any]:
        try:
            record, journal = runner.get_run(run_id)
        except WorkletError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return record.to_public_dict(include_entries=True, journal=journal)

    @app.get("/api/runs/{run_id}/log", dependencies=[Depends(require_token)])
    def api_get_run_log(run_id: str, lang: str = "en") -> dict[str, Any]:
        log_path = paths.logs / f"{run_id}.jsonl"
        if not log_path.is_file():
            raise HTTPException(status_code=404, detail="Run log not found.")
        entries = RunJournal(log_path, run_id, "unknown").read_entries()
        use_lang = lang if lang in ALLOWED_LANGUAGES else "en"
        return {"run_id": run_id, "language": use_lang, "entries": entries, "lines": format_log_lines(entries, use_lang)}

    @app.post("/api/runs/{run_id}/approve", dependencies=[Depends(require_token)])
    def api_approve_run(run_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        approval_id = str(payload.get("approval_id", ""))
        # Default is ALWAYS False (No).
        approved = bool(payload.get("approved", False))
        try:
            matched = runner.resolve_approval(run_id, approval_id, approved=approved)
        except WorkletError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        if not matched:
            raise HTTPException(status_code=409, detail="Approval ID not pending.")
        return {"resolved": True, "approved": approved}

    @app.post("/api/runs/{run_id}/resume", dependencies=[Depends(require_token)])
    def api_resume_run(run_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        continue_run = bool((payload or {}).get("continue", True))
        try:
            matched = runner.resume_run(run_id, continue_run=continue_run)
        except WorkletError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        if not matched:
            raise HTTPException(status_code=409, detail="Run is not waiting for browser handover.")
        return {"resumed": continue_run, "stopped": not continue_run}

    @app.post("/api/runs/{run_id}/watch", dependencies=[Depends(require_token)])
    def api_watch_run(run_id: str) -> dict[str, Any]:
        try:
            runner.request_watch(run_id)
        except WorkletError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"watch_requested": True}

    @app.post("/api/runs/{run_id}/undo", dependencies=[Depends(require_token)])
    def api_undo_run(run_id: str) -> dict[str, Any]:
        try:
            summary = runner.undo(run_id)
        except (WorkletError, SandboxError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "restored": summary.restored,
            "trashed_created": summary.trashed_created,
            "skipped_conflicts": summary.skipped_conflicts,
            "irreversible_notices": summary.irreversible_notices,
        }

    @app.websocket("/ws/runs/{run_id}")
    async def ws_run_events(websocket: WebSocket, run_id: str) -> None:
        origin = websocket.headers.get("origin")
        ws_token = websocket.query_params.get("token")
        if not is_origin_allowed(origin, allowed_origins) or not verify_token(app.state.launch_token, ws_token):
            await websocket.close(code=1008)
            return

        try:
            record, journal = runner.get_run(run_id)
        except WorkletError:
            await websocket.close(code=1008)
            return

        await websocket.accept()
        queue = runner.subscribe(run_id)
        try:
            # Send initial snapshot so reconnecting clients catch up cleanly.
            await websocket.send_json(
                {
                    "type": "snapshot",
                    "run": record.to_public_dict(include_entries=True, journal=journal),
                }
            )
            while True:
                if record.status in {"completed", "failed", "cancelled"} and queue.empty():
                    break
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=1.0)
                    await websocket.send_json(event)
                except asyncio.TimeoutError:
                    continue
        except WebSocketDisconnect:
            pass
        finally:
            runner.unsubscribe(run_id, queue)

    # --- Serve built React SPA if frontend/dist exists ---

    if dist_dir.is_dir():
        assets_dir = dist_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}", response_class=HTMLResponse)
        def serve_spa(full_path: str) -> HTMLResponse:
            if full_path.startswith("api/") or full_path.startswith("ws/"):
                raise HTTPException(status_code=404, detail="Not found")
            index_file = dist_dir / "index.html"
            if not index_file.is_file():
                raise HTTPException(status_code=404, detail="Frontend build missing.")
            raw_html = index_file.read_text(encoding="utf-8")
            meta_tag = f'<meta name="worklet-token" content="{html.escape(app.state.launch_token, quote=True)}" />'
            injected = raw_html.replace("</head>", f"  {meta_tag}\n</head>", 1)
            return HTMLResponse(content=injected, headers={"Cache-Control": "no-store"})

    return app


def run_server(port: int = DEFAULT_PORT) -> None:
    """Start Worklet strictly on 127.0.0.1 and print the per-launch URL + token."""
    import uvicorn

    token = generate_launch_token()
    app = create_app(port=port, launch_token=token)
    print(f"{APP_NAME} listening on http://{DEFAULT_HOST}:{port}")
    uvicorn.run(app, host=DEFAULT_HOST, port=port, log_level="info")


if __name__ == "__main__":
    run_server()
