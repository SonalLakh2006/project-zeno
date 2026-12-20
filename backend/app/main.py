from __future__ import annotations

import hmac
from contextlib import asynccontextmanager
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.v1 import academics, assessments, auth, careers, ecosystem, exams, mentor, opportunities, planner, portfolio, teacher
from app.core.config import get_settings
from app.core.database import Base, SessionLocal, engine, ensure_schema_migrations
from app.core.rate_limiter import rate_limiter
import app.models  # noqa: F401 — ensure all ORM tables are registered
from app.models.core_models import User
from app.services.domain_registry import seed_registry
from app.services.llm_gateway import get_provider_statuses

settings = get_settings()

_CSRF_SAFE_METHODS = {"GET", "HEAD", "OPTIONS", "TRACE"}
_CSRF_EXEMPT_PATHS = {
    "/api/v1/auth/login",
    "/api/v1/auth/register",
    "/api/v1/auth/forgot-password",
    "/api/v1/auth/reset-password",
}


def _origin_allowed(origin: str, request: Request) -> bool:
    if not origin:
        return True
    parsed_origin = urlparse(origin)
    origin_netloc = f"{parsed_origin.scheme}://{parsed_origin.netloc}".rstrip("/")
    allowed = {o.rstrip("/") for o in settings.cors_origins}
    req_host = request.headers.get("host", "")
    if req_host:
        allowed.add(f"http://{req_host}")
        allowed.add(f"https://{req_host}")
    return origin_netloc in allowed


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    ensure_schema_migrations(engine)
    db = SessionLocal()
    try:
        seed_registry(db)
        # Backfill unique ZENO IDs for any existing users without modifying records
        missing_id_users = db.query(User).filter(User.zeno_id == None).all()
        if missing_id_users:
            for u in missing_id_users:
                u.zeno_id = auth.generate_zeno_id(db, u.full_name)
            db.commit()
    finally:
        db.close()
    yield


app = FastAPI(
    title="Project ZENO API",
    description="Universal AI-Powered Education, Personal Growth, Career Intelligence and Professional Development Ecosystem.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-CSRF-Token", "X-Zeno-Client", "Accept"],
)


_CSP_POLICY = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com data:; "
    "img-src 'self' data: blob: https:; "
    "connect-src 'self'; "
    "frame-ancestors 'none'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'"
)


def _apply_security_headers(response, request: Request) -> None:
    s = get_settings()
    response.headers["Content-Security-Policy"] = _CSP_POLICY
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["X-XSS-Protection"] = "0"
    response.headers["Permissions-Policy"] = "camera=(self), microphone=(), geolocation=()"
    if s.env == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if request.url.path.startswith("/api/v1/auth"):
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["Pragma"] = "no-cache"


@app.exception_handler(Exception)
async def _unhandled_exception_handler(request: Request, _exc: Exception):
    resp = JSONResponse(
        status_code=500,
        content={"detail": "An internal server error occurred. Please try again later."},
    )
    _apply_security_headers(resp, request)
    return resp


@app.middleware("http")
async def csrf_and_security_headers(request: Request, call_next):
    s = get_settings()
    # Double-submit CSRF protection for cookie-authenticated state-changing requests.
    # Bearer-authenticated API clients (Authorization header) are exempt because browsers
    # never attach Authorization automatically on cross-site requests.
    if request.method not in _CSRF_SAFE_METHODS and request.url.path not in _CSRF_EXEMPT_PATHS:
        auth_header = request.headers.get("authorization", "")
        has_bearer = auth_header.lower().startswith("bearer ") and bool(auth_header[7:].strip())
        has_auth_cookie = bool(
            request.cookies.get(s.cookie_access_name)
            or request.cookies.get(s.cookie_refresh_name)
        )
        if has_auth_cookie and not has_bearer:
            origin = request.headers.get("origin", "")
            if origin and not _origin_allowed(origin, request):
                resp = JSONResponse(
                    status_code=403,
                    content={"detail": "CSRF validation failed: cross-origin request rejected."},
                )
                _apply_security_headers(resp, request)
                return resp
            csrf_cookie = request.cookies.get(s.cookie_csrf_name, "")
            csrf_header = request.headers.get(s.csrf_header_name, "")
            if not csrf_cookie or not csrf_header or not hmac.compare_digest(csrf_cookie, csrf_header):
                resp = JSONResponse(
                    status_code=403,
                    content={"detail": "CSRF token missing or invalid. Please refresh and try again."},
                )
                _apply_security_headers(resp, request)
                return resp

    response = await call_next(request)
    _apply_security_headers(response, request)
    return response


@app.get("/api/v1/health")
def health():
    db_ok = True
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
    providers = [
        {"name": p.name, "configured": p.configured, "model": p.model}
        for p in get_provider_statuses()
    ]
    rl = rate_limiter.status(probe=True)
    redis_healthy = rl["redis_reachable"] if rl["configured"] else None
    overall_ok = db_ok and (not rl["configured"] or rl["redis_reachable"])
    return {
        "status": "ok" if overall_ok else "degraded",
        "backend_available": True,
        "app": settings.app_name,
        "env": settings.env,
        "database_connected": db_ok,
        "redis": {
            "configured": rl["configured"],
            "connected": bool(redis_healthy),
            "status": rl["status"],
        },
        "llm_available": any(p["configured"] for p in providers),
        "llm_providers": providers,
        "rate_limiting": rl,
    }


prefix = "/api/v1"
app.include_router(auth.router, prefix=prefix)
app.include_router(careers.router, prefix=prefix)
app.include_router(planner.router, prefix=prefix)
app.include_router(mentor.router, prefix=prefix)
app.include_router(academics.router, prefix=prefix)
app.include_router(teacher.router, prefix=prefix)
app.include_router(assessments.router, prefix=prefix)
app.include_router(portfolio.router, prefix=prefix)
app.include_router(exams.router, prefix=prefix)
app.include_router(opportunities.router, prefix=prefix)
app.include_router(ecosystem.intel_router, prefix=prefix)
app.include_router(ecosystem.network_router, prefix=prefix)
app.include_router(ecosystem.notif_router, prefix=prefix)
app.include_router(ecosystem.admin_router, prefix=prefix)
app.include_router(ecosystem.parent_router, prefix=prefix)
app.include_router(ecosystem.privacy_router, prefix=prefix)
