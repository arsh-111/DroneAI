"""FastAPI app: /api routes, typed error envelope, and same-origin SPA hosting."""

from __future__ import annotations

import logging
import threading
import uuid
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from sentinel import __version__
from sentinel.agent import LLMRuntime, build_runtime
from sentinel.alerts import AlertSink, LocalLogSink
from sentinel.api.dependencies import SessionLimits, SessionManager
from sentinel.api.routes import analyst, missions, records, scenarios
from sentinel.api.routes.missions import StaleRevision
from sentinel.config import settings
from sentinel.renderer import RenderCache

log = logging.getLogger("sentinel.api")


class Health(BaseModel):
    status: str
    version: str
    # Startup reasoning mode for the console label (D-025): provider name only, never the model ID.
    # Per-answer mode can still fall back (busy, rate_limited, ...); each answer carries its own.
    reasoning_mode: str  # llm | deterministic
    reasoning_provider: str | None
    reasoning_reason: str | None


class ErrorBody(BaseModel):
    code: str
    message: str
    request_id: str


class ErrorResponse(BaseModel):
    error: ErrorBody


def _error(status: int, code: str, message: str, request: Request) -> JSONResponse:
    body = ErrorResponse(
        error=ErrorBody(code=code, message=message, request_id=request.state.request_id)
    )
    return JSONResponse(body.model_dump(), status_code=status)


def create_app(
    static_dir: Path | None = None,
    data_dir: Path | None = None,
    limits: SessionLimits | None = None,
    sink: AlertSink | None = None,
    llm: LLMRuntime | None = None,
) -> FastAPI:
    static_dir = (static_dir or settings.static_dir).resolve()
    data_dir = data_dir or settings.data_dir
    app = FastAPI(
        title="SentinelAI API",
        version=__version__,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.state.sessions = SessionManager(data_dir / "sessions", limits or SessionLimits())
    app.state.renders = RenderCache(data_dir / "render_cache")  # immutable synthetic assets only
    app.state.sink = sink or LocalLogSink()
    app.state.mission_locks = {}
    app.state.mission_locks_guard = threading.Lock()
    app.state.allowed_origins = settings.allowed_origins
    app.state.llm = llm or build_runtime(settings, data_dir)

    @app.middleware("http")
    async def request_id(request: Request, call_next):
        request.state.request_id = uuid.uuid4().hex
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        code = {
            403: "forbidden",
            404: "not_found",
            405: "method_not_allowed",
            409: "conflict",
            503: "unavailable",
        }.get(exc.status_code, "http_error")
        return _error(exc.status_code, code, str(exc.detail), request)

    @app.exception_handler(StaleRevision)
    async def stale_revision(request: Request, exc: StaleRevision):
        body = ErrorResponse(
            error=ErrorBody(
                code="stale_revision",
                message="Mission revision changed; current snapshot attached",
                request_id=request.state.request_id,
            )
        ).model_dump()
        body["snapshot"] = exc.snapshot.model_dump(mode="json")
        return JSONResponse(body, status_code=409)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        return _error(422, "validation_error", "Request validation failed", request)

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        log.exception("unhandled error request_id=%s", request.state.request_id)
        return _error(500, "internal_error", "Internal server error", request)

    @app.get("/api/health", response_model=Health)
    def health() -> Health:
        rt = app.state.llm
        return Health(
            status="ok",
            version=__version__,
            reasoning_mode="llm" if rt.provider else "deterministic",
            reasoning_provider=rt.provider_name,
            reasoning_reason=rt.disabled_reason,
        )

    app.include_router(scenarios.router)
    app.include_router(missions.router)
    app.include_router(records.router)
    app.include_router(analyst.router)

    # Unknown /api paths must be JSON 404s, never the SPA shell.
    @app.api_route(
        "/api/{rest:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        include_in_schema=False,
    )
    def api_not_found(rest: str):
        raise StarletteHTTPException(404, "Unknown API route")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        index = static_dir / "index.html"
        if not index.is_file():
            raise StarletteHTTPException(404, "Frontend build not found")
        target = (static_dir / path).resolve()
        if path and target.is_relative_to(static_dir) and target.is_file():
            return FileResponse(target)
        # A missing file-like path (has an extension) is a real 404, not the SPA shell.
        if "." in Path(path).name:
            raise StarletteHTTPException(404, "Static asset not found")
        return FileResponse(index)

    return app


app = create_app()
