"""FastAPI application entrypoint, security middleware, observability, and routing."""

from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import structlog
from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.api.deps import limiter
from app.api.health import router as health_router
from app.api.v1.audit import router as audit_router
from app.api.v1.auth import router as auth_router
from app.api.v1.incidents import router as incidents_router
from app.api.v1.monitors import router as monitors_router
from app.api.v1.notifications import router as notifications_router
from app.api.v1.remediations import router as remediations_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.metrics import (
    HTTP_ERRORS_TOTAL,
    HTTP_REQUEST_DURATION_SECONDS,
    HTTP_REQUESTS_TOTAL,
)

logger = structlog.get_logger(__name__)
MAX_REQUEST_BODY_BYTES = 1_048_576  # 1 MiB


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Initialize logging and fail-safe configuration validation on startup."""
    cfg = get_settings()
    configure_logging(log_level=cfg.log_level, log_format=cfg.log_format, service="api")
    logger.info("pulseguard_api_starting", environment=cfg.app_env)
    yield
    logger.info("pulseguard_api_stopped")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = get_settings()
    limiter.enabled = settings.rate_limit_enabled

    application = FastAPI(
        title="PulseGuard API",
        description="Self-Healing Website & API Health Monitoring Platform",
        version="0.1.0",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    application.state.limiter = limiter
    application.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore[arg-type]

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )

    @application.middleware("http")
    async def request_guard_and_observability_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        content_length = request.headers.get("content-length")
        if (
            content_length
            and content_length.isdigit()
            and int(content_length) > MAX_REQUEST_BODY_BYTES
        ):
            return JSONResponse(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                content={"detail": "Request payload exceeds maximum allowed size"},
            )

        raw_req_id = request.headers.get("x-request-id", "")
        request_id = raw_req_id[:64] if raw_req_id.isalnum() else str(uuid.uuid4())
        structlog.contextvars.bind_contextvars(request_id=request_id)

        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            route = request.scope.get("route")
            route_path = getattr(route, "path", request.url.path)
            HTTP_ERRORS_TOTAL.labels(method=request.method, route=route_path).inc()
            logger.exception("unhandled_api_exception", method=request.method, path=route_path)
            return JSONResponse(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                content={"detail": "Internal server error", "request_id": request_id},
            )
        finally:
            structlog.contextvars.unbind_contextvars("request_id")

        elapsed = time.perf_counter() - start
        route = request.scope.get("route")
        route_path = getattr(route, "path", "unmatched")

        if route_path != "/metrics":
            HTTP_REQUESTS_TOTAL.labels(
                method=request.method,
                route=route_path,
                status_code=str(response.status_code),
            ).inc()
            HTTP_REQUEST_DURATION_SECONDS.labels(
                method=request.method,
                route=route_path,
            ).observe(elapsed)
            if response.status_code >= 500:
                HTTP_ERRORS_TOTAL.labels(method=request.method, route=route_path).inc()

        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        if not request.url.path.startswith(("/docs", "/redoc")):
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:"
            )
        if settings.app_env == "production":
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

        return response

    application.include_router(health_router)
    application.include_router(auth_router, prefix="/api/v1")
    application.include_router(monitors_router, prefix="/api/v1")
    application.include_router(incidents_router, prefix="/api/v1")
    application.include_router(notifications_router, prefix="/api/v1")
    application.include_router(remediations_router, prefix="/api/v1")
    application.include_router(audit_router, prefix="/api/v1")

    if settings.serve_frontend_dist:
        dist_root = Path(settings.frontend_dist_dir).resolve()
        index_html = dist_root / "index.html"
        if dist_root.is_dir() and index_html.is_file():
            assets_dir = dist_root / "assets"
            if assets_dir.is_dir():
                application.mount(
                    "/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets"
                )

            @application.get("/{full_path:path}", include_in_schema=False)
            async def serve_spa(full_path: str) -> FileResponse:
                if full_path == "api" or full_path.startswith("api/"):
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
                candidate = (dist_root / full_path).resolve()
                if full_path and candidate.is_file() and candidate.is_relative_to(dist_root):
                    return FileResponse(candidate)
                return FileResponse(index_html)

    return application


app = create_app()
