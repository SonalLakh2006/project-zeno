from __future__ import annotations

import re
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.audit import log_audit
from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    rate_limiter,
    verify_password,
)
from app.models.core_models import (
    Consent,
    Institution,
    RefreshToken,
    StudentProfile,
    TeacherProfile,
    User,
)

router = APIRouter(prefix="/auth", tags=["auth"])
settings = get_settings()

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
VALID_ROLES = {"student", "teacher", "admin", "parent"}


class RegisterIn(BaseModel):
    email: str
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=150)
    role: str = "student"
    country: str = "India"
    preferred_language: str = "English"
    age: int | None = Field(default=None, ge=10, le=100)
    institution_name: str = ""
    accept_terms: bool = True


class LoginIn(BaseModel):
    email: str
    password: str


class RefreshIn(BaseModel):
    refresh_token: str


class StudentOnboardingIn(BaseModel):
    education_level: str = ""
    institution_name: str = ""
    board_or_university: str = ""
    current_year_or_class: str = ""
    stream_or_department: str = ""
    domain_code: str = ""
    subjects: list[str] = []
    previous_performance: str = ""
    career_ambition: str = ""
    interests: list[str] = []
    existing_skills: list[str] = []
    certifications: list[str] = []
    learning_preferences: list[str] = []
    daily_study_minutes: int = Field(default=120, ge=15, le=720)
    exam_targets: list[str] = []
    accessibility_requirements: str = ""
    learning_speed: str = "steady"
    headline: str = ""
    bio: str = ""
    github_url: str = ""
    linkedin_url: str = ""
    portfolio_url: str = ""
    visibility: str = "connections"


class TeacherProfileIn(BaseModel):
    institution_name: str = ""
    department: str = ""
    designation: str = "Faculty"
    qualifications: str = ""
    specializations: list[str] = []
    bio: str = ""


def generate_zeno_id(db: Session, full_name: str) -> str:
    base = re.sub(r"[^A-Z0-9]+", "", (full_name or "USER").upper().split()[0])[:10] or "USER"
    for _ in range(10):
        candidate = f"ZENO-{base}-{secrets.token_hex(2).upper()}"
        if not db.query(User).filter_by(zeno_id=candidate).first():
            return candidate
    return f"ZENO-{secrets.token_hex(4).upper()}"


def _serialize_user(db: Session, user: User) -> dict:
    data: dict = {
        "id": user.id,
        "zeno_id": user.zeno_id or "",
        "username": user.username or "",
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "institution_id": user.institution_id,
        "country": user.country,
        "city": user.city or "",
        "preferred_language": user.preferred_language,
        "age": user.age,
        "is_minor": user.is_minor,
        "onboarding_completed": user.onboarding_completed,
    }
    if user.role == "student":
        p = db.query(StudentProfile).filter_by(user_id=user.id).first()
        if p:
            data["profile"] = {
                "education_level": p.education_level,
                "institution_name": p.institution_name,
                "board_or_university": p.board_or_university,
                "current_year_or_class": p.current_year_or_class,
                "stream_or_department": p.stream_or_department,
                "domain_code": p.domain_code,
                "subjects": p.subjects or [],
                "previous_performance": p.previous_performance,
                "career_ambition": p.career_ambition,
                "interests": p.interests or [],
                "existing_skills": p.existing_skills or [],
                "certifications": p.certifications or [],
                "learning_preferences": p.learning_preferences or [],
                "daily_study_minutes": p.daily_study_minutes,
                "exam_targets": p.exam_targets or [],
                "accessibility_requirements": p.accessibility_requirements,
                "learning_speed": p.learning_speed,
                "consistency_score": p.consistency_score,
                "current_streak_days": p.current_streak_days,
                "headline": p.headline,
                "bio": p.bio,
                "github_url": p.github_url,
                "linkedin_url": p.linkedin_url,
                "portfolio_url": p.portfolio_url,
                "visibility": p.visibility,
            }
    elif user.role == "teacher":
        t = db.query(TeacherProfile).filter_by(user_id=user.id).first()
        if t:
            data["profile"] = {
                "institution_name": t.institution_name,
                "department": t.department,
                "designation": t.designation,
                "qualifications": t.qualifications,
                "specializations": t.specializations or [],
                "bio": t.bio,
            }
    return data


def _issue_tokens(db: Session, user: User) -> dict:
    access = create_access_token(user.id, user.role, user.institution_id)
    raw_refresh, digest, expires = generate_refresh_token()
    db.add(RefreshToken(user_id=user.id, token_hash=digest, expires_at=expires))
    db.commit()
    return {
        "access_token": access,
        "refresh_token": raw_refresh,
        "token_type": "bearer",
        "expires_in": settings.access_token_expire_minutes * 60,
        "user": _serialize_user(db, user),
    }


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(payload: RegisterIn, request: Request, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "unknown"
    rate_limiter.check(f"auth:{ip}", settings.rate_limit_auth_per_min)

    email = payload.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    role = payload.role.strip().lower()
    if role not in VALID_ROLES:
        raise HTTPException(status_code=400, detail=f"Invalid role. Choose from: {', '.join(sorted(VALID_ROLES))}")
    if role == "admin" and not settings.allow_admin_self_register:
        log_audit(db, actor_id=None, actor_role=None, action="auth.register_admin", outcome="denied", ip_address=ip, details={"email": email})
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator accounts cannot be self-registered. Contact platform administration.",
        )
    if not payload.accept_terms:
        raise HTTPException(status_code=400, detail="You must accept the terms and privacy notice.")
    if db.query(User).filter_by(email=email).first():
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    institution_id = None
    if payload.institution_name.strip():
        slug = re.sub(r"[^a-z0-9]+", "-", payload.institution_name.lower()).strip("-")[:80] or "inst"
        inst = db.query(Institution).filter_by(slug=slug).first()
        if not inst:
            inst = Institution(name=payload.institution_name.strip(), slug=slug, country=payload.country)
            db.add(inst)
            db.flush()
        institution_id = inst.id

    is_minor = bool(payload.age is not None and payload.age < 18)
    user = User(
        email=email,
        zeno_id=generate_zeno_id(db, payload.full_name),
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        role=role,
        institution_id=institution_id,
        country=payload.country.strip() or "India",
        preferred_language=payload.preferred_language.strip() or "English",
        age=payload.age,
        is_minor=is_minor,
        onboarding_completed=(role in {"admin", "parent"}),
    )
    db.add(user)
    db.flush()

    db.add(Consent(user_id=user.id, consent_type="terms", granted=True))
    db.add(Consent(user_id=user.id, consent_type="ai_personalization", granted=True))
    if role == "student":
        db.add(
            StudentProfile(
                user_id=user.id,
                institution_name=payload.institution_name.strip(),
                visibility="private" if is_minor else "connections",
            )
        )
    elif role == "teacher":
        db.add(TeacherProfile(user_id=user.id, institution_name=payload.institution_name.strip()))

    db.commit()
    db.refresh(user)
    log_audit(db, actor_id=user.id, actor_role=user.role, institution_id=user.institution_id, action="auth.register", target_type="user", target_id=user.id, ip_address=ip)
    return _issue_tokens(db, user)


_DUMMY_HASH = hash_password("zeno-timing-mitigation-placeholder-0000")


@router.post("/login")
def login(payload: LoginIn, request: Request, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "unknown"
    rate_limiter.check(f"auth:{ip}", settings.rate_limit_auth_per_min)

    email = payload.email.strip().lower()
    user = db.query(User).filter_by(email=email).first()
    password_ok = verify_password(payload.password, user.password_hash if user else _DUMMY_HASH)
    if not user or not user.is_active or user.deleted_at is not None or not password_ok:
        log_audit(db, actor_id=user.id if user else None, actor_role=user.role if user else None, action="auth.login", outcome="denied", ip_address=ip, details={"email": email})
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    log_audit(db, actor_id=user.id, actor_role=user.role, institution_id=user.institution_id, action="auth.login", target_type="user", target_id=user.id, ip_address=ip)
    return _issue_tokens(db, user)


@router.post("/refresh")
def refresh(payload: RefreshIn, request: Request, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "unknown"
    rate_limiter.check(f"auth_refresh:{ip}", settings.rate_limit_auth_per_min)
    digest = hash_token(payload.refresh_token)
    rt = db.query(RefreshToken).filter_by(token_hash=digest).first()
    now = datetime.now(timezone.utc)
    if not rt or rt.revoked_at is not None:
        raise HTTPException(status_code=401, detail="Refresh token is invalid or revoked.")
    exp = rt.expires_at if rt.expires_at.tzinfo else rt.expires_at.replace(tzinfo=timezone.utc)
    if exp < now:
        raise HTTPException(status_code=401, detail="Refresh token has expired.")
    user = db.get(User, rt.user_id)
    if not user or not user.is_active or user.deleted_at is not None:
        raise HTTPException(status_code=401, detail="Account is inactive.")
    rt.revoked_at = now
    return _issue_tokens(db, user)


@router.post("/logout")
def logout(payload: RefreshIn, db: Session = Depends(get_db)):
    digest = hash_token(payload.refresh_token)
    rt = db.query(RefreshToken).filter_by(token_hash=digest).first()
    if rt and rt.revoked_at is None:
        rt.revoked_at = datetime.now(timezone.utc)
        db.commit()
    return {"status": "logged_out"}


@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _serialize_user(db, user)


@router.put("/onboarding/student")
def update_student_onboarding(
    payload: StudentOnboardingIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.role != "student":
        raise HTTPException(status_code=403, detail="Only student accounts can update a student profile.")
    p = db.query(StudentProfile).filter_by(user_id=user.id).first()
    if not p:
        p = StudentProfile(user_id=user.id)
        db.add(p)
    for field, val in payload.model_dump().items():
        if field == "domain_code" and not val and p.domain_code:
            continue
        if field == "visibility" and user.is_minor and val == "community":
            # Minor privacy safeguard: default away from open community exposure
            val = "connections"
        setattr(p, field, val)
    if payload.education_level or payload.career_ambition:
        user.onboarding_completed = True
    db.commit()
    return _serialize_user(db, user)


@router.put("/onboarding/teacher")
def update_teacher_profile(
    payload: TeacherProfileIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.role != "teacher":
        raise HTTPException(status_code=403, detail="Only teacher accounts can update a teacher profile.")
    t = db.query(TeacherProfile).filter_by(user_id=user.id).first()
    if not t:
        t = TeacherProfile(user_id=user.id)
        db.add(t)
    for field, val in payload.model_dump().items():
        setattr(t, field, val)
    user.onboarding_completed = True
    db.commit()
    return _serialize_user(db, user)
