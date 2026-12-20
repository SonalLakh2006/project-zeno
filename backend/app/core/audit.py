from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.core_models import AuditLog


def log_audit(
    db: Session,
    *,
    actor_id: str | None,
    actor_role: str | None,
    action: str,
    target_type: str = "",
    target_id: str | None = None,
    outcome: str = "allowed",
    institution_id: str | None = None,
    ip_address: str | None = None,
    details: dict | None = None,
) -> None:
    entry = AuditLog(
        actor_id=actor_id,
        actor_role=actor_role,
        institution_id=institution_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        outcome=outcome,
        ip_address=ip_address,
        details=details or {},
    )
    db.add(entry)
    db.commit()
