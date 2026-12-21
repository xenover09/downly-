"""FastAPI application entrypoint with security middleware, rate limiting, and error handling."""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from typing import Optional

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware

from app.api.routes import router as api_router
from app.core.config import Settings, get_settings
from app.core.exceptions import DownlyError, RateLimitExceededError
from app.core.logging import configure_logging
from app.core.rate_limiter import SlidingWindowRateLimiter
from app.schemas.media import ErrorResponse
from app.services.download_jobs import JobManager

_JOB_STATUS_PREFIX = "/api/v1/media/engine/jobs/"

# API responses are never rendered; the desktop launcher serves the React build
# from the same origin, so HTML/assets need a browser-compatible policy.
_API_CONTENT_SECURITY_POLICY = "default-src 'none'; frame-ancestors 'none'"
_FRONTEND_CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob: https:; "
    "media-src 'self' blob:; "
    "connect-src 'self'; "
    "font-src 'self' data:; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'"
)



def _is_job_polling_request(method: str, path: str) -> bool:
    """Job polling/file streaming, saves, and local library reads skip rate limiting."""
    if path.startswith("/api/v1/desktop/library"):
        return True
    if not path.startswith(_JOB_STATUS_PREFIX):
        return False
    if method == "GET":
        return True
    if method == "DELETE":
        return True
    # POST /api/v1/media/engine/jobs/{job_id}/save moves a finished job into the library.
    return method == "POST" and path.rstrip("/").endswith("/save")


class SecurityAndLimitsMiddleware(BaseHTTPMiddleware):
    """Applies security headers, request body size limits, and per-IP rate limiting."""

    def __init__(self, app, settings: Settings, rate_limiter: SlidingWindowRateLimiter) -> None:
        super().__init__(app)
        self.settings = settings
        self.rate_limiter = rate_limiter

    def _client_key(self, request: Request) -> str:
        if self.settings.trust_proxy_headers:
            forwarded = request.headers.get("x-forwarded-for")
            if forwarded:
                return forwarded.split(",")[0].strip()
        return request.client.host if request.client else "unknown"

    async def dispatch(self, request: Request, call_next):
        request_id = str(uuid.uuid4())[:8]
        request.state.request_id = request_id

        # yt-dlp extraction/download engine is local-only by default in production.
        if request.url.path.startswith("/api/v1/media/engine") and not self.settings.engine_api_enabled:
            return JSONResponse(
                status_code=404,
                content=ErrorResponse(
                    code="not_found",
                    message="Not found.",
                    request_id=request_id,
                ).model_dump(),
            )

        # Enforce Content-Length limit on incoming requests
        content_length = request.headers.get("content-length")
        if content_length and content_length.isdigit():
            if int(content_length) > self.settings.max_request_body_bytes:
                return JSONResponse(
                    status_code=413,
                    content=ErrorResponse(
                        code="payload_too_large",
                        message="Request body exceeds maximum allowed size.",
                        request_id=request_id,
                    ).model_dump(),
                )

        # Apply rate limiting to API endpoints (skip OPTIONS preflight, /health, and job polling)
        skip_rate_limit = (
            request.method == "OPTIONS"
            or request.url.path.endswith("/health")
            or _is_job_polling_request(request.method, request.url.path)
        )
        if request.url.path.startswith("/api/") and not skip_rate_limit:
            allowed, remaining, retry_after = self.rate_limiter.check(self._client_key(request))
            if not allowed:
                err = RateLimitExceededError(retry_after)
                return JSONResponse(
                    status_code=err.status_code,
                    headers={"Retry-After": str(retry_after)},
                    content=ErrorResponse(
                        code=err.code,
                        message=err.message,
                        detail=err.detail,
                        request_id=request_id,
                    ).model_dump(),
                )
        else:
            remaining = self.settings.rate_limit_requests

        response = await call_next(request)

        # Security headers
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            _API_CONTENT_SECURITY_POLICY
            if request.url.path.startswith("/api/")
            else _FRONTEND_CONTENT_SECURITY_POLICY
        )
        response.headers["X-Request-ID"] = request_id
        if request.url.path.startswith("/api/"):
            response.headers["X-RateLimit-Remaining"] = str(remaining)
            response.headers.setdefault("Cache-Control", "no-store")
        return response


def create_app(
    *,
    settings: Optional[Settings] = None,
    http_client: Optional[httpx.AsyncClient] = None,
    verify_dns: bool = True,
) -> FastAPI:
    """Create and configure the DOWNLY FastAPI application."""
    cfg = settings or get_settings()
    configure_logging(cfg.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        owns_client = http_client is None
        client = http_client or httpx.AsyncClient(
            timeout=httpx.Timeout(cfg.request_timeout_seconds),
            limits=httpx.Limits(max_keepalive_connections=20, max_connections=50),
            follow_redirects=False,
        )
        app.state.http_client = client
        app.state.verify_dns = verify_dns
        job_manager = JobManager(cfg)
        app.state.job_manager = job_manager
        try:
            yield
        finally:
            await run_in_threadpool(job_manager.shutdown)
            if owns_client:
                await client.aclose()

    app = FastAPI(
        title=cfg.app_name,
        version=cfg.app_version,
        docs_url="/api/docs" if cfg.app_env == "development" else None,
        redoc_url=None,
        lifespan=lifespan,
    )
    if settings is not None:
        app.dependency_overrides[get_settings] = lambda: cfg

    rate_limiter = SlidingWindowRateLimiter(
        max_requests=cfg.rate_limit_requests,
        window_seconds=cfg.rate_limit_window_seconds,
    )

    app.add_middleware(SecurityAndLimitsMiddleware, settings=cfg, rate_limiter=rate_limiter)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Accept"],
        expose_headers=["Content-Disposition", "X-Request-ID", "X-RateLimit-Remaining"],
    )

    @app.exception_handler(DownlyError)
    async def downly_error_handler(request: Request, exc: DownlyError) -> JSONResponse:
        req_id = getattr(request.state, "request_id", None)
        return JSONResponse(
            status_code=exc.status_code,
            content=ErrorResponse(
                code=exc.code,
                message=exc.message,
                detail=exc.detail,
                platform=exc.platform,
                request_id=req_id,
            ).model_dump(),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        req_id = getattr(request.state, "request_id", None)
        return JSONResponse(
            status_code=422,
            content=ErrorResponse(
                code="validation_error",
                message="Invalid request parameters.",
                detail="Please check the submitted URL and try again.",
                request_id=req_id,
            ).model_dump(),
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        req_id = getattr(request.state, "request_id", None)
        return JSONResponse(
            status_code=500,
            content=ErrorResponse(
                code="internal_error",
                message="An unexpected server error occurred.",
                detail="Please try again shortly.",
                request_id=req_id,
            ).model_dump(),
        )

    app.include_router(api_router)
    return app


app = create_app()
