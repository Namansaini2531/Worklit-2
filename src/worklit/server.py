"""Minimal FastAPI skeleton bound to 127.0.0.1 with per-launch token and Origin checks."""

from __future__ import annotations

from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse

from .auth import allowed_origins_for_port, generate_launch_token, is_origin_allowed, verify_token
from .catalogue import export_catalogue_metadata, validate_and_compile_workflow
from .config import APP_NAME, APP_VERSION, DEFAULT_HOST, DEFAULT_PORT, ENGINE_NAME, WorklitPaths
from .db import WorklitDB
from .models import SchemaValidationError, SecretViolationError


def create_app(
    *,
    data_dir: str | None = None,
    port: int = DEFAULT_PORT,
    launch_token: str | None = None,
    extra_origins: tuple[str, ...] = (),
) -> FastAPI:
    """Create a Worklit FastAPI application with strict loopback security."""
    paths = WorklitPaths.from_root(data_dir).ensure_dirs()
    db = WorklitDB(paths.db_path)
    token = launch_token or generate_launch_token()
    allowed_origins = allowed_origins_for_port(port, extra_origins=extra_origins)

    app = FastAPI(title=APP_NAME, version=APP_VERSION, docs_url=None, redoc_url=None)
    app.state.paths = paths
    app.state.db = db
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

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "app": APP_NAME, "engine": ENGINE_NAME}

    @app.get("/api/catalogue", dependencies=[Depends(require_token)])
    def get_catalogue() -> dict[str, Any]:
        return {"steps": export_catalogue_metadata()}

    @app.post("/api/workflows/validate", dependencies=[Depends(require_token)])
    def validate_workflow(payload: dict[str, Any]) -> dict[str, Any]:
        raw = payload.get("workflow", payload)
        is_draft = bool(payload.get("is_model_draft", False))
        try:
            compiled = validate_and_compile_workflow(raw, is_model_draft=is_draft)
        except (SchemaValidationError, SecretViolationError) as exc:
            raise HTTPException(
                status_code=422,
                detail=str(exc),
            ) from exc
        return {"valid": True, "workflow": compiled}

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
