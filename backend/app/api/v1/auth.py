from __future__ import annotations

import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.audit import log_audit
from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import extract_access_token, get_current_user
from app.core.security import (
    clear_auth_cookies,
    create_access_token,
    decode_access_token,
    generate_csrf_token,
    generate_refresh_token,
    generate_reset_token,
    hash_password,
    hash_token,
    new_uuid,
    rate_limiter,
    revocation_store,
    set_auth_cookies,
    set_csrf_cookie,
    verify_password,
)
from app.core.totp import (
    build_otpauth_uri,
    generate_recovery_codes,
    generate_totp_secret,
    verify_and_consume_recovery_code,
    verify_totp,
)
from app.models.core_models import (
    Consent,
    Institution,
    PasswordResetToken,
    RefreshToken,
    StudentProfile,
    TeacherProfile,
    User,
)
from app.services.email_service import send_password_reset_email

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
    mfa_code: str | None = None


class MfaSetupIn(BaseModel):
    password: str


class MfaEnableIn(BaseModel):
    code: str = Field(min_length=6, max_length=20)


class MfaDisableIn(BaseModel):
    password: str
    code: str = Field(min_length=6, max_length=20)


class MfaRegenerateIn(BaseModel):
    password: str
    code: str = Field(min_length=6, max_length=20)


class RefreshIn(BaseModel):
    refresh_token: str | None = None


class ForgotPasswordIn(BaseModel):
    email: str


class ResetPasswordIn(BaseModel):
    token: str = Field(min_length=16, max_length=256)
    new_password: str = Field(min_length=8, max_length=128)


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
        "mfa_enabled": bool(user.mfa_enabled),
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


def _revoke_user_refresh_tokens(db: Session, user_id: str, reason: str, family_id: str | None = None) -> int:
    now = datetime.now(timezone.utc)
    q = db.query(RefreshToken).filter(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
    if family_id:
        q = q.filter(RefreshToken.family_id == family_id)
    rows = q.all()
    for row in rows:
        row.revoked_at = now
        row.revoked_reason = reason
    return len(rows)


def _issue_tokens(
    db: Session,
    user: User,
    response: Response,
    request: Request,
    family_id: str | None = None,
) -> dict:
    s = get_settings()
    access = create_access_token(user.id, user.role, user.institution_id)
    raw_refresh, digest, expires = generate_refresh_token()
    fam = family_id or new_uuid()
    db.add(RefreshToken(user_id=user.id, family_id=fam, token_hash=digest, expires_at=expires))
    db.commit()

    csrf_token = generate_csrf_token()
    set_auth_cookies(response, access, raw_refresh, csrf_token)

    is_web_client = request.headers.get("x-zeno-client", "").lower() == "web"
    body: dict = {
        "token_type": "bearer" if not is_web_client else "cookie",
        "expires_in": s.access_token_expire_minutes * 60,
        "csrf_token": csrf_token,
        "user": _serialize_user(db, user),
    }
    if not is_web_client:
        # Backward compatibility for API clients & non-browser integrations
        body["access_token"] = access
        body["refresh_token"] = raw_refresh
    return body


@router.get("/csrf")
def get_csrf(response: Response):
    token = generate_csrf_token()
    set_csrf_cookie(response, token)
    return {"csrf_token": token}


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(payload: RegisterIn, request: Request, response: Response, db: Session = Depends(get_db)):
    s = get_settings()
    ip = request.client.host if request.client else "unknown"
    rate_limiter.check(f"auth:{ip}", s.rate_limit_auth_per_min)

    email = payload.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    role = payload.role.strip().lower()
    if role not in VALID_ROLES:
        raise HTTPException(status_code=400, detail=f"Invalid role. Choose from: {', '.join(sorted(VALID_ROLES))}")
    if role == "admin" and not s.allow_admin_self_register:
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
    return _issue_tokens(db, user, response, request)


_DUMMY_HASH = hash_password("zeno-timing-mitigation-placeholder-0000")


@router.post("/login")
def login(payload: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    s = get_settings()
    ip = request.client.host if request.client else "unknown"
    rate_limiter.check(f"auth:{ip}", s.rate_limit_auth_per_min)

    email = payload.email.strip().lower()
    user = db.query(User).filter_by(email=email).first()
    password_ok = verify_password(payload.password, user.password_hash if user else _DUMMY_HASH)
    if not user or not user.is_active or user.deleted_at is not None or not password_ok:
        log_audit(db, actor_id=user.id if user else None, actor_role=user.role if user else None, action="auth.login", outcome="denied", ip_address=ip, details={"email": email})
        return _error_clearing_cookies(401, "Invalid email or password.")

    if user.mfa_enabled and user.mfa_secret:
        mfa_code = (payload.mfa_code or "").strip()
        if not mfa_code:
            resp = JSONResponse(
                status_code=401,
                content={
                    "detail": "Two-factor authentication code required.",
                    "mfa_required": True,
                },
            )
            clear_auth_cookies(resp)
            return resp
        rate_limiter.check(f"mfa:{user.id}", 10)
        ok, matched_step = verify_totp(user.mfa_secret, mfa_code, last_step=user.mfa_last_step)
        if ok:
            user.mfa_last_step = matched_step
            db.commit()
        else:
            rec_ok, remaining = verify_and_consume_recovery_code(mfa_code, list(user.mfa_recovery_hashes or []))
            if not rec_ok:
                log_audit(db, actor_id=user.id, actor_role=user.role, action="auth.mfa_login", outcome="denied", ip_address=ip)
                return _error_clearing_cookies(401, "Invalid two-factor authentication or recovery code.")
            user.mfa_recovery_hashes = remaining
            db.commit()
            log_audit(db, actor_id=user.id, actor_role=user.role, action="auth.mfa_recovery_used", target_type="user", target_id=user.id, ip_address=ip, details={"remaining_codes": len(remaining)})

    log_audit(db, actor_id=user.id, actor_role=user.role, institution_id=user.institution_id, action="auth.login", target_type="user", target_id=user.id, ip_address=ip)
    return _issue_tokens(db, user, response, request)


def _error_clearing_cookies(status_code: int, detail: str) -> JSONResponse:
    """Return an error JSONResponse with matching Set-Cookie deletion headers.

    FastAPI discards headers set on an injected `Response` when `HTTPException` is raised,
    so auth errors that must clear cookies must return a `JSONResponse` directly.
    """
    resp = JSONResponse(status_code=status_code, content={"detail": detail})
    clear_auth_cookies(resp)
    return resp


@dataclass
class _RefreshFlight:
    cond: threading.Condition = field(default_factory=threading.Condition)
    done: bool = False
    waiters: int = 0
    ok: bool = False
    status_code: int = 401
    detail: str = "Refresh token is invalid or revoked."
    access_token: str = ""
    refresh_token: str = ""
    csrf_token: str = ""
    expires_in: int = 0
    user_data: dict | None = None


_REFRESH_FLIGHTS_LOCK = threading.Lock()
_REFRESH_FLIGHTS: dict[str, _RefreshFlight] = {}


def _build_refresh_success_response(
    flight: _RefreshFlight,
    response: Response,
    request: Request,
) -> dict:
    set_auth_cookies(response, flight.access_token, flight.refresh_token, flight.csrf_token)
    is_web_client = request.headers.get("x-zeno-client", "").lower() == "web"
    body: dict = {
        "token_type": "bearer" if not is_web_client else "cookie",
        "expires_in": flight.expires_in,
        "csrf_token": flight.csrf_token,
        "user": flight.user_data,
    }
    if not is_web_client:
        body["access_token"] = flight.access_token
        body["refresh_token"] = flight.refresh_token
    return body


@router.post("/refresh")
def refresh(request: Request, response: Response, payload: RefreshIn | None = None, db: Session = Depends(get_db)):
    s = get_settings()
    ip = request.client.host if request.client else "unknown"
    rate_limiter.check(f"auth_refresh:{ip}", s.rate_limit_auth_per_min)

    raw_token = (payload.refresh_token if payload and payload.refresh_token else None) or request.cookies.get(s.cookie_refresh_name)
    if not raw_token:
        return _error_clearing_cookies(401, "Refresh token is required.")

    digest = hash_token(raw_token)

    # Single-flight coalescing for truly simultaneous overlapping refresh calls using the same token.
    # Once the leader finishes and overlapping waiters consume the result, the flight entry is
    # removed immediately (no post-completion grace window), preserving strict sequential reuse detection.
    is_leader = False
    with _REFRESH_FLIGHTS_LOCK:
        flight = _REFRESH_FLIGHTS.get(digest)
        if flight is None or flight.done:
            flight = _RefreshFlight()
            _REFRESH_FLIGHTS[digest] = flight
            is_leader = True
        else:
            flight.waiters += 1

    if not is_leader:
        try:
            with flight.cond:
                if not flight.done:
                    flight.cond.wait(timeout=5.0)
            if not flight.done:
                return _error_clearing_cookies(401, "Refresh request timed out. Please sign in again.")
            if not flight.ok:
                return _error_clearing_cookies(flight.status_code, flight.detail)
            return _build_refresh_success_response(flight, response, request)
        finally:
            with _REFRESH_FLIGHTS_LOCK:
                flight.waiters -= 1
                if flight.done and flight.waiters <= 0 and _REFRESH_FLIGHTS.get(digest) is flight:
                    _REFRESH_FLIGHTS.pop(digest, None)

    try:
        rt = db.query(RefreshToken).filter_by(token_hash=digest).first()
        now = datetime.now(timezone.utc)
        if not rt:
            flight.detail = "Refresh token is invalid or revoked."
            return _error_clearing_cookies(401, flight.detail)

        if rt.revoked_at is not None:
            # Token reuse detected! Revoke entire session family (or all user tokens for legacy rows).
            revoked_count = _revoke_user_refresh_tokens(db, rt.user_id, reason="reuse_detected", family_id=rt.family_id)
            db.commit()
            log_audit(
                db,
                actor_id=rt.user_id,
                actor_role=None,
                action="auth.refresh_reuse",
                target_type="refresh_token",
                target_id=rt.id,
                outcome="denied",
                ip_address=ip,
                details={"revoked_sessions": revoked_count},
            )
            flight.detail = "Refresh token reuse detected. Please sign in again."
            return _error_clearing_cookies(401, flight.detail)

        exp = rt.expires_at if rt.expires_at.tzinfo else rt.expires_at.replace(tzinfo=timezone.utc)
        if exp < now:
            rt.revoked_at = now
            rt.revoked_reason = "expired"
            db.commit()
            flight.detail = "Refresh token has expired."
            return _error_clearing_cookies(401, flight.detail)

        user = db.get(User, rt.user_id)
        if not user or not user.is_active or user.deleted_at is not None:
            flight.detail = "Account is inactive."
            return _error_clearing_cookies(401, flight.detail)

        # Atomic conditional rotation prevents two workers from ever minting two replacements.
        updated = (
            db.query(RefreshToken)
            .filter(RefreshToken.id == rt.id, RefreshToken.revoked_at.is_(None))
            .update({"revoked_at": now, "revoked_reason": "rotated"}, synchronize_session=False)
        )
        if updated != 1:
            db.rollback()
            revoked_count = _revoke_user_refresh_tokens(db, rt.user_id, reason="reuse_detected", family_id=rt.family_id)
            db.commit()
            flight.detail = "Refresh token reuse detected. Please sign in again."
            return _error_clearing_cookies(401, flight.detail)

        access = create_access_token(user.id, user.role, user.institution_id)
        raw_refresh, new_digest, expires = generate_refresh_token()
        fam = rt.family_id or new_uuid()
        db.add(RefreshToken(user_id=user.id, family_id=fam, token_hash=new_digest, expires_at=expires))
        db.commit()

        flight.ok = True
        flight.status_code = 200
        flight.access_token = access
        flight.refresh_token = raw_refresh
        flight.csrf_token = generate_csrf_token()
        flight.expires_in = s.access_token_expire_minutes * 60
        flight.user_data = _serialize_user(db, user)
        return _build_refresh_success_response(flight, response, request)
    finally:
        with flight.cond:
            flight.done = True
            flight.cond.notify_all()
        with _REFRESH_FLIGHTS_LOCK:
            if flight.waiters <= 0 and _REFRESH_FLIGHTS.get(digest) is flight:
                _REFRESH_FLIGHTS.pop(digest, None)


@router.post("/logout")
def logout(request: Request, response: Response, payload: RefreshIn | None = None, db: Session = Depends(get_db)):
    s = get_settings()
    # Immediately revoke the presented access token JTI (if any) for its remaining TTL
    acc_token, _src = extract_access_token(request)
    if acc_token:
        try:
            acc_payload = decode_access_token(acc_token)
            remaining_ttl = max(1, int(acc_payload.get("exp", 0)) - int(time.time()))
            revocation_store.revoke_jti(acc_payload.get("jti", ""), remaining_ttl)
        except HTTPException:
            pass

    raw_token = (payload.refresh_token if payload and payload.refresh_token else None) or request.cookies.get(s.cookie_refresh_name)
    if raw_token:
        digest = hash_token(raw_token)
        rt = db.query(RefreshToken).filter_by(token_hash=digest).first()
        if rt:
            if rt.family_id:
                _revoke_user_refresh_tokens(db, rt.user_id, reason="logout", family_id=rt.family_id)
            elif rt.revoked_at is None:
                rt.revoked_at = datetime.now(timezone.utc)
                rt.revoked_reason = "logout"
            db.commit()
            log_audit(db, actor_id=rt.user_id, actor_role=None, action="auth.logout", target_type="refresh_token", target_id=rt.id)
    clear_auth_cookies(response)
    return {"status": "logged_out"}


@router.post("/logout-all")
def logout_all(response: Response, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    s = get_settings()
    revoked = _revoke_user_refresh_tokens(db, user.id, reason="logout_all")
    db.commit()
    revocation_store.revoke_user_before(user.id, s.access_token_expire_minutes * 60)
    clear_auth_cookies(response)
    log_audit(db, actor_id=user.id, actor_role=user.role, institution_id=user.institution_id, action="auth.logout_all", details={"revoked_tokens": revoked})
    return {"status": "logged_out_all", "revoked_tokens": revoked}


@router.post("/forgot-password")
def forgot_password(
    payload: ForgotPasswordIn,
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    s = get_settings()
    ip = request.client.host if request.client else "unknown"
    email = payload.email.strip().lower()
    rate_limiter.check(f"pwd_reset_ip:{ip}", s.rate_limit_reset_per_min)
    if email:
        rate_limiter.check(f"pwd_reset_acct:{hash_token(email)[:16]}", s.rate_limit_reset_per_min)

    generic = {
        "status": "accepted",
        "message": "If an account matches that email address, password reset instructions have been sent.",
    }
    if not EMAIL_RE.match(email):
        return generic

    user = db.query(User).filter_by(email=email).first()
    if not user or not user.is_active or user.deleted_at is not None:
        return generic

    now = datetime.now(timezone.utc)
    # Invalidate any prior unused reset tokens for this account
    prior = (
        db.query(PasswordResetToken)
        .filter(PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None))
        .all()
    )
    for item in prior:
        item.used_at = now

    raw_tok, digest, expires = generate_reset_token(s.password_reset_expire_minutes)
    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=digest,
            expires_at=expires,
            requested_ip=ip,
        )
    )
    db.commit()

    reset_url = f"{s.frontend_base_url}/reset-password?token={quote(raw_tok)}"
    # Background dispatch prevents synchronous SMTP latency from leaking account existence.
    background_tasks.add_task(
        send_password_reset_email, user.email, reset_url, s.password_reset_expire_minutes
    )
    log_audit(
        db,
        actor_id=user.id,
        actor_role=user.role,
        institution_id=user.institution_id,
        action="auth.password_reset_requested",
        target_type="user",
        target_id=user.id,
        ip_address=ip,
        details={"delivery_mode": "background"},
    )
    return generic


@router.post("/reset-password")
def reset_password(payload: ResetPasswordIn, request: Request, response: Response, db: Session = Depends(get_db)):
    s = get_settings()
    ip = request.client.host if request.client else "unknown"
    rate_limiter.check(f"pwd_reset_confirm:{ip}", s.rate_limit_reset_per_min)

    digest = hash_token(payload.token.strip())
    rec = db.query(PasswordResetToken).filter_by(token_hash=digest).first()
    now = datetime.now(timezone.utc)
    if not rec or rec.used_at is not None:
        raise HTTPException(status_code=400, detail="Password reset token is invalid or has already been used.")
    exp = rec.expires_at if rec.expires_at.tzinfo else rec.expires_at.replace(tzinfo=timezone.utc)
    if exp < now:
        rec.used_at = now
        db.commit()
        raise HTTPException(status_code=400, detail="Password reset token has expired. Please request a new one.")

    user = db.get(User, rec.user_id)
    if not user or not user.is_active or user.deleted_at is not None:
        raise HTTPException(status_code=400, detail="Password reset token is invalid.")

    user.password_hash = hash_password(payload.new_password)
    rec.used_at = now
    revoked_count = _revoke_user_refresh_tokens(db, user.id, reason="password_reset")
    db.commit()
    revocation_store.revoke_user_before(user.id, s.access_token_expire_minutes * 60)
    clear_auth_cookies(response)
    log_audit(
        db,
        actor_id=user.id,
        actor_role=user.role,
        institution_id=user.institution_id,
        action="auth.password_reset_completed",
        target_type="user",
        target_id=user.id,
        ip_address=ip,
        details={"revoked_sessions": revoked_count},
    )
    return {"status": "password_updated", "message": "Your password has been updated. Please sign in again."}


# =====================================================================
# OPTIONAL TOTP TWO-FACTOR AUTHENTICATION (MFA)
# =====================================================================
@router.get("/mfa/status")
def mfa_status(user: User = Depends(get_current_user)):
    return {
        "mfa_enabled": bool(user.mfa_enabled),
        "setup_pending": bool(user.mfa_pending_secret),
        "recovery_codes_remaining": len(user.mfa_recovery_hashes or []),
    }


@router.post("/mfa/setup")
def mfa_setup(payload: MfaSetupIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rate_limiter.check(f"mfa_setup:{user.id}", 10)
    if not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")
    if user.mfa_enabled:
        raise HTTPException(status_code=400, detail="Two-factor authentication is already enabled.")
    secret = generate_totp_secret()
    user.mfa_pending_secret = secret
    db.commit()
    return {
        "secret": secret,
        "otpauth_uri": build_otpauth_uri(secret, user.email, get_settings().app_name),
        "notice": "Enter the 6-digit code from your authenticator app to activate two-factor authentication.",
    }


@router.post("/mfa/enable")
def mfa_enable(payload: MfaEnableIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rate_limiter.check(f"mfa_verify:{user.id}", 10)
    if not user.mfa_pending_secret:
        raise HTTPException(status_code=400, detail="No pending MFA setup found. Start setup first.")
    ok, matched_step = verify_totp(user.mfa_pending_secret, payload.code)
    if not ok:
        raise HTTPException(status_code=400, detail="Invalid 6-digit verification code.")
    plain_codes, hashed_codes = generate_recovery_codes(8)
    user.mfa_secret = user.mfa_pending_secret
    user.mfa_pending_secret = None
    user.mfa_enabled = True
    user.mfa_last_step = matched_step
    user.mfa_recovery_hashes = hashed_codes
    db.commit()
    log_audit(db, actor_id=user.id, actor_role=user.role, institution_id=user.institution_id, action="auth.mfa_enabled", target_type="user", target_id=user.id)
    return {
        "mfa_enabled": True,
        "recovery_codes": plain_codes,
        "notice": "Save these single-use recovery codes securely. They will not be shown again.",
    }


@router.post("/mfa/disable")
def mfa_disable(payload: MfaDisableIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rate_limiter.check(f"mfa_verify:{user.id}", 10)
    if not user.mfa_enabled or not user.mfa_secret:
        raise HTTPException(status_code=400, detail="Two-factor authentication is not enabled.")
    if not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")
    ok, _step = verify_totp(user.mfa_secret, payload.code, last_step=user.mfa_last_step)
    if not ok:
        rec_ok, _rem = verify_and_consume_recovery_code(payload.code, list(user.mfa_recovery_hashes or []))
        if not rec_ok:
            raise HTTPException(status_code=401, detail="Invalid authenticator or recovery code.")
    user.mfa_enabled = False
    user.mfa_secret = None
    user.mfa_pending_secret = None
    user.mfa_last_step = None
    user.mfa_recovery_hashes = []
    db.commit()
    log_audit(db, actor_id=user.id, actor_role=user.role, institution_id=user.institution_id, action="auth.mfa_disabled", target_type="user", target_id=user.id)
    return {"mfa_enabled": False}


@router.post("/mfa/recovery-codes/regenerate")
def mfa_regenerate_recovery(payload: MfaRegenerateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rate_limiter.check(f"mfa_verify:{user.id}", 10)
    if not user.mfa_enabled or not user.mfa_secret:
        raise HTTPException(status_code=400, detail="Two-factor authentication is not enabled.")
    if not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")
    ok, matched_step = verify_totp(user.mfa_secret, payload.code, last_step=user.mfa_last_step)
    if not ok:
        raise HTTPException(status_code=401, detail="Invalid 6-digit authenticator code.")
    plain_codes, hashed_codes = generate_recovery_codes(8)
    user.mfa_last_step = matched_step
    user.mfa_recovery_hashes = hashed_codes
    db.commit()
    log_audit(db, actor_id=user.id, actor_role=user.role, institution_id=user.institution_id, action="auth.mfa_recovery_regenerated", target_type="user", target_id=user.id)
    return {
        "recovery_codes": plain_codes,
        "notice": "Previous recovery codes have been invalidated. Store these new codes securely.",
    }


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
