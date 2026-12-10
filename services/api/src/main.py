import os
import time
import uuid
import logging
import threading
from collections import deque
from typing import Dict, Deque
from fastapi import FastAPI, Request, HTTPException, status
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from .config import settings
from .database import engine, Base
from .routers import auth, workspaces, documents, conversations, health

# Configure logging
logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] [%(name)s] %(message)s",
)
logger = logging.getLogger("researchpilot")

# Ensure local SQLite / serverless tables exist cleanly; Postgres schemas can also use Alembic migrations
if settings.DATABASE_URL.startswith("sqlite") or settings.ENVIRONMENT == "development" or os.environ.get("VERCEL") == "1":
    Base.metadata.create_all(bind=engine)


class SlidingWindowRateLimiter:
    """Thread-safe per-client sliding-window (60s) rate limiter with bounded key eviction."""
    def __init__(self, max_requests_per_minute: int, max_tracked_clients: int = 5000) -> None:
        self.max_requests = max_requests_per_minute
        self.window_seconds = 60.0
        self.max_tracked_clients = max_tracked_clients
        self._hits: Dict[str, Deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, client_key: str) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            if len(self._hits) > self.max_tracked_clients:
                stale = [k for k, dq in self._hits.items() if not dq or dq[-1] < cutoff]
                for k in stale:
                    del self._hits[k]
            q = self._hits.setdefault(client_key, deque())
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= self.max_requests:
                return False, 0
            q.append(now)
            return True, max(0, self.max_requests - len(q))

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


def _get_client_ip(request: Request) -> str:
    """Extracts client IP safely from edge-verified proxy headers when trusted."""
    if os.environ.get("VERCEL") == "1":
        vercel_ip = request.headers.get("x-vercel-forwarded-for")
        if vercel_ip:
            return vercel_ip.split(",")[0].strip()
    if settings.TRUST_PROXY_HEADERS:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


rate_limiter = SlidingWindowRateLimiter(settings.RATE_LIMIT_PER_MINUTE)
auth_rate_limiter = SlidingWindowRateLimiter(settings.AUTH_RATE_LIMIT_PER_MINUTE)
_RATE_LIMIT_EXEMPT_PATHS = {"/health/live", "/health/ready", "/docs", "/redoc", "/openapi.json"}
_AUTH_STRICT_PATHS = {"/api/v1/auth/login", "/api/v1/auth/register"}

app = FastAPI(
    title="ResearchPilot API",
    version="1.0.0",
    description="Evidence-grounded multi-document research API with verified source citations.",
    docs_url="/docs" if settings.expose_api_docs else None,
    redoc_url="/redoc" if settings.expose_api_docs else None,
    openapi_url="/openapi.json" if settings.expose_api_docs else None,
)

# CORS Middleware (no blanket third-party wildcard; optional explicit CORS_ORIGIN_REGEX)
cors_kwargs = {
    "allow_origins": settings.cors_origins,
    "allow_credentials": True,
    "allow_methods": ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    "allow_headers": ["Authorization", "Content-Type", "X-Request-ID"],
}
if settings.CORS_ORIGIN_REGEX:
    cors_kwargs["allow_origin_regex"] = settings.CORS_ORIGIN_REGEX

app.add_middleware(CORSMiddleware, **cors_kwargs)


@app.middleware("http")
async def request_tracing_and_rate_limit_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
    request.state.request_id = request_id
    start_time = time.perf_counter()

    # Enforce sliding-window rate limits (with tighter cap on authentication endpoints)
    if settings.RATE_LIMIT_ENABLED and request.url.path not in _RATE_LIMIT_EXEMPT_PATHS and request.method != "OPTIONS":
        client_host = _get_client_ip(request)
        if request.url.path in _AUTH_STRICT_PATHS:
            auth_allowed, _ = auth_rate_limiter.allow(f"auth:{client_host}")
            if not auth_allowed:
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={
                        "error": {
                            "code": "RATE_LIMIT_EXCEEDED",
                            "message": f"Authentication rate limit of {settings.AUTH_RATE_LIMIT_PER_MINUTE} requests/minute exceeded.",
                            "request_id": request_id,
                        }
                    },
                    headers={
                        "X-Request-ID": request_id,
                        "Retry-After": "60",
                        "X-RateLimit-Limit": str(settings.AUTH_RATE_LIMIT_PER_MINUTE),
                        "X-RateLimit-Remaining": "0",
                    },
                )

        allowed, remaining = rate_limiter.allow(client_host)
        if not allowed:
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={
                    "error": {
                        "code": "RATE_LIMIT_EXCEEDED",
                        "message": f"Rate limit of {settings.RATE_LIMIT_PER_MINUTE} requests/minute exceeded.",
                        "request_id": request_id,
                    }
                },
                headers={
                    "X-Request-ID": request_id,
                    "Retry-After": "60",
                    "X-RateLimit-Limit": str(settings.RATE_LIMIT_PER_MINUTE),
                    "X-RateLimit-Remaining": "0",
                },
            )
    else:
        remaining = settings.RATE_LIMIT_PER_MINUTE

    response = await call_next(request)

    duration_ms = (time.perf_counter() - start_time) * 1000
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Response-Time-Ms"] = f"{duration_ms:.2f}"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if request.url.path.startswith("/api/v1/"):
        response.headers["Cache-Control"] = "no-store"
    if settings.RATE_LIMIT_ENABLED and request.url.path not in _RATE_LIMIT_EXEMPT_PATHS:
        response.headers["X-RateLimit-Limit"] = str(settings.RATE_LIMIT_PER_MINUTE)
        response.headers["X-RateLimit-Remaining"] = str(remaining)

    # Structured metadata logging (never log document contents or tokens)
    logger.info(
        f"req_id={request_id} method={request.method} path={request.url.path} "
        f"status={response.status_code} latency={duration_ms:.2f}ms"
    )
    return response


# Global Error Envelope Exception Handler
@app.exception_handler(HTTPException)
async def custom_http_exception_handler(request: Request, exc: HTTPException):
    request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    detail = exc.detail
    if isinstance(detail, dict):
        code = detail.get("code", "ERROR")
        message = detail.get("message", "An error occurred.")
    else:
        code = "HTTP_ERROR"
        message = str(detail)

    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "request_id": request_id,
            }
        },
        headers={"X-Request-ID": request_id},
    )


@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception):
    request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    logger.exception(f"Unhandled exception req_id={request_id}: {exc}")
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error": {
                "code": "INTERNAL_SERVER_ERROR",
                "message": "An unexpected error occurred. Please try again later.",
                "request_id": request_id,
            }
        },
        headers={"X-Request-ID": request_id},
    )


# Mount routers
app.include_router(health.router)  # /health/live, /health/ready
app.include_router(auth.router, prefix="/api/v1")
app.include_router(workspaces.router, prefix="/api/v1")
app.include_router(documents.router, prefix="/api/v1")
app.include_router(conversations.router, prefix="/api/v1")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("services.api.src.main:app", host=settings.HOST, port=settings.PORT, reload=True)
