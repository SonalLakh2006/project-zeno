from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.v1 import academics, assessments, auth, careers, ecosystem, exams, mentor, opportunities, planner, portfolio, teacher
from app.core.config import get_settings
from app.core.database import Base, SessionLocal, engine, ensure_schema_migrations
import app.models  # noqa: F401 — ensure all ORM tables are registered
from app.models.core_models import User
from app.services.domain_registry import seed_registry
from app.services.llm_gateway import get_provider_statuses

settings = get_settings()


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
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["X-XSS-Protection"] = "0"
    response.headers["Permissions-Policy"] = "camera=(self), microphone=(), geolocation=()"
    if settings.env == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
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
    return {
        "status": "ok" if db_ok else "degraded",
        "app": settings.app_name,
        "env": settings.env,
        "database_connected": db_ok,
        "llm_available": any(p["configured"] for p in providers),
        "llm_providers": providers,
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
