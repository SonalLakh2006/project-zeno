from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.audit import log_audit
from app.core.config import get_settings
from app.core.database import get_db
from app.core.rate_limiter import revocation_store
from app.core.security import decode_access_token
from app.models.core_models import ParentStudentLink, User
from app.models.ecosystem_models import Classroom, ClassroomEnrollment

bearer_scheme = HTTPBearer(auto_error=False)


def extract_access_token(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = None,
) -> tuple[str | None, str | None]:
    """Extract access token from Authorization header (preferred) or HttpOnly cookie."""
    if credentials and credentials.credentials:
        return credentials.credentials, "bearer"
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        tok = auth_header[7:].strip()
        if tok:
            return tok, "bearer"
    cookie_tok = request.cookies.get(get_settings().cookie_access_name)
    if cookie_tok:
        return cookie_tok, "cookie"
    return None, None


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    token, source = extract_access_token(request, credentials)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    request.state.auth_source = source
    payload = decode_access_token(token)
    if revocation_store.is_revoked(payload.get("jti"), payload["sub"], int(payload.get("iat", 0))):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has been revoked. Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = db.get(User, payload["sub"])
    if not user or not user.is_active or user.deleted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account is inactive or has been deleted.",
        )
    return user


def require_role(*roles: str):
    def _dep(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access restricted to roles: {', '.join(roles)}.",
            )
        return user

    return _dep


def assert_can_view_student_records(
    db: Session,
    actor: User,
    student_id: str,
    request: Request | None = None,
) -> None:
    """Strictly enforce RBAC + tenant boundaries for reading student records."""
    if actor.id == student_id:
        return

    if actor.role == "teacher":
        enrolled = (
            db.query(ClassroomEnrollment.id)
            .join(Classroom, Classroom.id == ClassroomEnrollment.classroom_id)
            .filter(
                Classroom.teacher_id == actor.id,
                ClassroomEnrollment.student_id == student_id,
            )
            .first()
        )
        if enrolled:
            return

    if actor.role == "parent":
        link = (
            db.query(ParentStudentLink.id)
            .filter(
                ParentStudentLink.parent_id == actor.id,
                ParentStudentLink.student_id == student_id,
                ParentStudentLink.status == "active",
            )
            .first()
        )
        if link:
            return

    if actor.role == "admin" and actor.institution_id:
        target = db.get(User, student_id)
        if target and target.institution_id == actor.institution_id:
            return

    log_audit(
        db,
        actor_id=actor.id,
        actor_role=actor.role,
        institution_id=actor.institution_id,
        action="student_records.read",
        target_type="user",
        target_id=student_id,
        outcome="denied",
        ip_address=request.client.host if request and request.client else None,
        details={"reason": "RBAC boundary rejected cross-user access"},
    )
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="You are not authorized to access this student's private records.",
    )
