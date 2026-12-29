"""Worklit FastAPI server bound to 127.0.0.1 with per-launch token and Origin checks."""

from __future__ import annotations

from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse

from .auth import allowed_origins_for_port, generate_launch_token, is_origin_allowed, verify_token
from .catalogue import compute_risk_summary, export_catalogue_metadata, validate_and_compile_workflow
from .config import APP_NAME, APP_VERSION, DEFAULT_HOST, DEFAULT_PORT, ENGINE_NAME, WorklitPaths
from .credentials import ALLOWED_PROVIDERS, CredentialStore
from .db import WorklitDB
from .editor import apply_manual_edit
from .model_adapter import (
    ALL_PROVIDERS,
    DEFAULT_MODELS,
    LOCAL_PROVIDERS,
    ModelAdapter,
    build_model_adapter,
)
from .models import (
    CredentialStoreError,
    ModelError,
    SchemaValidationError,
    SecretViolationError,
    WorkflowNotFoundError,
)
from .planner import describe_workflow_plain, draft_workflow, edit_workflow_with_model
from .templates import get_template, list_templates
from .workflow_store import WorkflowStore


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
) -> FastAPI:
    """Create a Worklit FastAPI application with strict loopback security."""
    paths = WorklitPaths.from_root(data_dir).ensure_dirs()
    db = WorklitDB(paths.db_path)
    cred_store = credentials or CredentialStore()
    store = WorkflowStore(paths, db)
    token = launch_token or generate_launch_token()
    allowed_origins = allowed_origins_for_port(port, extra_origins=extra_origins)

    app = FastAPI(title=APP_NAME, version=APP_VERSION, docs_url=None, redoc_url=None)
    app.state.paths = paths
    app.state.db = db
    app.state.store = store
    app.state.credentials = cred_store
    app.state.launch_token = token
    app.state.allowed_origins = allowed_origins

    @app.middleware("http")
    async def check_origin(request: Request, call_next: Any) -> Any:
        origin = request.headers.get("origin")
        if not is_origin_allowed(origin, allowed_origins):
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={"error": "Origin not allowed."},
            )
        return await call_next(request)

    def require_token(x_worklit_token: str | None = Header(default=None)) -> None:
        if not verify_token(app.state.launch_token, x_worklit_token):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing or invalid X-Worklit-Token.",
            )

    def _resolve_adapter(payload: dict[str, Any]) -> ModelAdapter:
        if model_adapter_override is not None:
            return model_adapter_override
        provider = str(payload.get("provider") or db.get_setting("provider") or "gemini")
        model = payload.get("model") or db.get_setting("model")
        base_url = payload.get("base_url") or db.get_setting("base_url")
        local_only = bool(db.get_setting("local_only", False))
        return build_model_adapter(
            provider,
            model=model,
            base_url=base_url,
            local_only=local_only,
            credentials=cred_store,
        )

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "app": APP_NAME, "engine": ENGINE_NAME}

    @app.get("/api/catalogue", dependencies=[Depends(require_token)])
    def get_catalogue() -> dict[str, Any]:
        return {"steps": export_catalogue_metadata()}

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
        }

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
        # Never echo the saved key back to the caller.
        return {"saved": True, "provider": provider}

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

    @app.get("/api/runs", dependencies=[Depends(require_token)])
    def list_runs() -> dict[str, Any]:
        return {"runs": db.list_runs()}

    return app


def run_server(port: int = DEFAULT_PORT) -> None:
    """Start Worklit strictly on 127.0.0.1 and print the per-launch token."""
    import uvicorn

    token = generate_launch_token()
    app = create_app(port=port, launch_token=token)
    print(f"{APP_NAME} listening on http://{DEFAULT_HOST}:{port}")
    print(f"Launch token: {token}")
    uvicorn.run(app, host=DEFAULT_HOST, port=port, log_level="info")


if __name__ == "__main__":
    run_server()
