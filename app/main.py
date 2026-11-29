"""FastAPI application entrypoint for AeroSense Urban Air Quality Assistant."""
from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.db import engine, init_db
from app.exceptions import (
    AeroSenseBaseException,
    AQICalculationError,
    InvalidMediaUploadError,
    ProfileAccessDeniedError,
    ProfileNotFoundError,
    RecommendationGenerationError,
    SecurityValidationError,
)
from app.routers import (
    advisory_router,
    alternatives_router,
    consultation_router,
    iaq_router,
    impact_router,
    routines_router,
    session_router,
)
from app.security import TokenBucketRateLimiter

logger = logging.getLogger("aerosense")

_STRICT_APP_CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "img-src 'self' data:; "
    "font-src 'self' data:; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "frame-ancestors 'none';"
)

_DOCS_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "img-src 'self' data: https://fastapi.tiangolo.com; "
    "object-src 'none';"
)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Application lifecycle hook to initialize and cleanly dispose database resources."""
    init_db()
    logger.info("AeroSense application initialized successfully.")
    yield
    engine.dispose()


app = FastAPI(
    title="AeroSense",
    description="GenAI-powered Urban Air Quality Assistant helping families navigate winter smog.",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

settings = get_settings()

# GZip Compression
app.add_middleware(GZipMiddleware, minimum_size=1000)

# Safe CORS Configuration (never combine wildcard origin with credentials)
_allow_credentials = "*" not in settings.allowed_origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=_allow_credentials,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

# Configurable Thread-Safe Token Bucket Rate Limiter
_rate_per_sec = max(settings.rate_limit_requests / max(settings.rate_limit_window_seconds, 1), 1.0)
rate_limiter = TokenBucketRateLimiter(
    rate=_rate_per_sec,
    capacity=float(max(settings.rate_limit_requests, 60)),
)


@app.middleware("http")
async def security_and_rate_limit_middleware(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """Enforce rate limits and inject strict HTTP security headers."""
    client_ip = request.client.host if request.client else "unknown"
    path = request.url.path

    if not (path.startswith("/static") or path in ("/health", "/")):
        if not rate_limiter.consume(client_ip):
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={"error": "RateLimitExceeded", "detail": "Rate limit exceeded. Please try again shortly."},
            )

    response = await call_next(request)

    # Strict Security Headers
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = _DOCS_CSP if path in ("/docs", "/redoc") else _STRICT_APP_CSP

    return response


# --- Global Exception Handlers ---


@app.exception_handler(ProfileNotFoundError)
async def profile_not_found_handler(_: Request, exc: ProfileNotFoundError) -> JSONResponse:
    """Handle missing profile lookups."""
    return JSONResponse(
        status_code=status.HTTP_404_NOT_FOUND,
        content={"error": "ProfileNotFound", "detail": exc.message},
    )


@app.exception_handler(ProfileAccessDeniedError)
async def profile_access_denied_handler(_: Request, exc: ProfileAccessDeniedError) -> JSONResponse:
    """Handle unauthorized cross-session profile access attempts."""
    return JSONResponse(
        status_code=status.HTTP_403_FORBIDDEN,
        content={"error": "ProfileAccessDenied", "detail": exc.message},
    )


@app.exception_handler(SecurityValidationError)
async def security_validation_handler(_: Request, exc: SecurityValidationError) -> JSONResponse:
    """Handle security red-line infractions."""
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": "SecurityValidationError", "detail": exc.message},
    )


@app.exception_handler(InvalidMediaUploadError)
async def invalid_media_handler(_: Request, exc: InvalidMediaUploadError) -> JSONResponse:
    """Handle unsupported or malformed uploaded media payloads."""
    return JSONResponse(
        status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        content={"error": "InvalidMediaUpload", "detail": exc.message},
    )


@app.exception_handler(AQICalculationError)
async def aqi_calculation_handler(_: Request, exc: AQICalculationError) -> JSONResponse:
    """Handle air quality calculation discrepancies."""
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"error": "AQICalculationError", "detail": exc.message},
    )


@app.exception_handler(RecommendationGenerationError)
async def recommendation_error_handler(_: Request, exc: RecommendationGenerationError) -> JSONResponse:
    """Handle recommendation pipeline failures."""
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"error": "RecommendationGenerationError", "detail": exc.message},
    )


@app.exception_handler(AeroSenseBaseException)
async def aerosense_base_handler(_: Request, exc: AeroSenseBaseException) -> JSONResponse:
    """Catch-all for domain exceptions respecting declared HTTP status code."""
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": exc.__class__.__name__, "detail": exc.message},
    )


# --- Sub-Routers Mount ---
app.include_router(session_router)
app.include_router(advisory_router)
app.include_router(routines_router)
app.include_router(iaq_router)
app.include_router(alternatives_router)
app.include_router(impact_router)
app.include_router(consultation_router)


# --- Static Web View ---
BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "app" / "static"

if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/health", tags=["Health"], summary="Health check probe")
def health_check() -> dict[str, str]:
    """Liveness probe reporting application status."""
    return {
        "status": "healthy",
        "service": "AeroSense",
        "version": settings.version,
        "provider": settings.llm_provider,
    }


@app.get("/", summary="Serve primary AeroSense web application", include_in_schema=False)
def index_page() -> Response:
    """Serve the canonical single-page accessible web interface."""
    static_index = STATIC_DIR / "index.html"
    if static_index.is_file():
        return FileResponse(str(static_index))

    return JSONResponse(
        content={
            "service": "AeroSense",
            "message": "Welcome to AeroSense Urban Air Quality Assistant API. Visit /docs for OpenAPI documentation.",
        }
    )
