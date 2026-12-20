"""Smart Opportunity Intelligence API.

Features:
- Discovery & personalized ranking across all 10+ opportunity categories
- Strict source provenance (verified_portal | institution_published | teacher_published)
- Never fabricates opportunities or dates
- Student bookmarking & full application tracking workflow
- Deadline reminders & notification sync
- Unified calendar view & RFC 5545 iCalendar (.ics) export
- Teacher & Institution publishing with RBAC, URL validation & audit logging
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.audit import log_audit
from app.core.database import get_db
from app.core.deps import get_current_user, require_role
from app.models.career_models import Roadmap
from app.models.core_models import Notification, StudentProfile, User
from app.models.ecosystem_models import (
    AcademicSubject,
    CalendarEvent,
    Classroom,
    ClassroomEnrollment,
    Opportunity,
    OpportunityApplication,
    OpportunityBookmark,
    OpportunityStatusHistory,
)

router = APIRouter(prefix="/opportunities", tags=["opportunities"])

OPPORTUNITY_CATEGORIES = [
    ("hackathon", "Hackathons"),
    ("scholarship", "Scholarships"),
    ("internship", "Internships"),
    ("competition", "Competitions"),
    ("workshop", "Workshops"),
    ("college_event", "College Events"),
    ("conference", "Conferences"),
    ("research", "Research Opportunities"),
    ("exam", "Entrance & Competitive Exams"),
    ("govt_recruitment", "Govt Exam Notifications & Recruitment"),
    ("admission", "Admissions & Deadlines"),
    ("certification", "Professional Certifications"),
]
VALID_TYPES = {k for k, _ in OPPORTUNITY_CATEGORIES} | {"fellowship"}
VALID_APP_STATUSES = {
    "interested",
    "saved",
    "application_started",
    "preparing",
    "applied",
    "under_review",
    "shortlisted",
    "interview_scheduled",
    "selected",
    "accepted",
    "rejected",
    "withdrawn",
    "expired",
}


class OpportunityCreateIn(BaseModel):
    title: str = Field(min_length=3, max_length=220)
    organization: str = Field(min_length=2, max_length=180)
    opportunity_type: str
    country: str = "India"
    domain_tags: list[str] = []
    education_levels: list[str] = []
    description: str = ""
    eligibility: str = ""
    required_qualifications: str = ""
    benefits: str = ""
    fee_or_stipend: str = ""
    location_or_mode: str = "Online"
    application_deadline: date | None = None
    event_date: date | None = None
    deadline_note: str = ""
    is_recurring: bool = False
    official_url: str = Field(min_length=8, max_length=500)
    source_name: str = ""
    notify_enrolled_students: bool = False


class OpportunityUpdateIn(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=220)
    organization: str | None = Field(default=None, min_length=2, max_length=180)
    opportunity_type: str | None = None
    country: str | None = None
    domain_tags: list[str] | None = None
    education_levels: list[str] | None = None
    description: str | None = None
    eligibility: str | None = None
    required_qualifications: str | None = None
    benefits: str | None = None
    fee_or_stipend: str | None = None
    location_or_mode: str | None = None
    application_deadline: date | None = None
    event_date: date | None = None
    deadline_note: str | None = None
    official_url: str | None = None
    source_name: str | None = None
    status: str | None = None


class ApplicationUpsertIn(BaseModel):
    status: str = "interested"
    application_url: str = ""
    application_ref: str = ""
    custom_deadline: date | None = None
    interview_date: date | None = None
    notes: str = ""
    next_step: str = ""
    result_note: str = ""
    reminder_enabled: bool = True
    reminder_days_before: int = Field(default=3, ge=0, le=90)
    reminder_schedule: list[int] = [14, 7, 3, 1, 0]
    sync_to_calendar: bool = True


class CalendarSyncIn(BaseModel):
    event_date: date | None = None
    title: str = ""
    event_type: str = "deadline"
    event_time: str = ""
    description: str = ""


def _validate_url(url: str) -> str:
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise HTTPException(
            status_code=400,
            detail="Please provide a valid official URL starting with https:// or http://.",
        )
    return cleaned


def _compute_relevance(opp: Opportunity, profile: StudentProfile | None, active_domain: str = "") -> tuple[int, list[str]]:
    if not profile:
        return 0, []
    score = 0
    reasons: list[str] = []
    tags = set(opp.domain_tags or [])
    p_domain = profile.domain_code or active_domain
    if p_domain and p_domain in tags:
        score += 50
        reasons.append(f"Matches your {p_domain.replace('_', ' ')} pathway")
    elif active_domain and active_domain in tags:
        score += 45
        reasons.append(f"Matches your active roadmap domain")

    edu_levels = set(opp.education_levels or [])
    if profile.education_level and profile.education_level in edu_levels:
        score += 20
        reasons.append(f"Eligible level: {profile.education_level.replace('_', ' ')}")

    text_blob = f"{opp.title} {opp.description} {opp.eligibility}".lower()
    for target in (profile.exam_targets or [])[:8]:
        t = str(target).strip().lower()
        if t and len(t) >= 2 and re.search(rf"(?<!\w){re.escape(t)}(?!\w)", text_blob):
            score += 25
            reasons.append(f"Matches target exam: {target}")
            break

    if opp.application_deadline and opp.application_deadline >= date.today():
        days_left = (opp.application_deadline - date.today()).days
        if days_left <= 14:
            score += 15
            reasons.append(f"Deadline in {days_left} day(s)")
        elif days_left <= 45:
            score += 5
    return score, reasons


def _serialize_opp(
    opp: Opportunity,
    *,
    is_bookmarked: bool = False,
    application: OpportunityApplication | None = None,
    relevance_score: int = 0,
    match_reasons: list[str] | None = None,
    current_user_id: str | None = None,
    current_user_role: str = "",
) -> dict:
    effective_deadline = None
    if application and application.custom_deadline:
        effective_deadline = application.custom_deadline
    elif opp.application_deadline:
        effective_deadline = opp.application_deadline

    days_until_deadline = (effective_deadline - date.today()).days if effective_deadline else None
    can_manage = bool(
        current_user_role in {"teacher", "admin"}
        and (
            opp.published_by_id == current_user_id
            or (current_user_role == "admin" and opp.source_type in {"institution", "teacher"})
        )
    )
    return {
        "id": opp.id,
        "title": opp.title,
        "organization": opp.organization,
        "opportunity_type": opp.opportunity_type,
        "country": opp.country,
        "domain_tags": opp.domain_tags or [],
        "education_levels": opp.education_levels or [],
        "description": opp.description or "",
        "eligibility": opp.eligibility or "",
        "required_qualifications": opp.required_qualifications or "",
        "benefits": opp.benefits or "",
        "fee_or_stipend": opp.fee_or_stipend or "",
        "location_or_mode": opp.location_or_mode or "Online / Verify on official portal",
        "application_deadline": opp.application_deadline.isoformat() if opp.application_deadline else None,
        "event_date": opp.event_date.isoformat() if opp.event_date else None,
        "effective_deadline": effective_deadline.isoformat() if effective_deadline else None,
        "days_until_deadline": days_until_deadline,
        "deadline_note": opp.deadline_note or "Verify on official portal",
        "is_recurring": bool(opp.is_recurring),
        "official_url": opp.official_url,
        "source_name": opp.source_name or opp.organization,
        "source_type": opp.source_type or "official_portal",
        "verification_status": opp.verification_status or "verified_portal",
        "status": opp.status or "active",
        "published_by_id": opp.published_by_id,
        "last_verified_date": opp.last_verified_date or "",
        "is_bookmarked": is_bookmarked,
        "can_manage": can_manage,
        "relevance_score": relevance_score,
        "match_reasons": match_reasons or [],
        "application": (
            {
                "id": application.id,
                "status": application.status,
                "application_url": application.application_url,
                "application_ref": application.application_ref or "",
                "applied_at": application.applied_at.isoformat() if application.applied_at else None,
                "custom_deadline": application.custom_deadline.isoformat() if application.custom_deadline else None,
                "interview_date": application.interview_date.isoformat() if application.interview_date else None,
                "notes": application.notes,
                "next_step": application.next_step,
                "result_note": application.result_note or "",
                "reminder_enabled": application.reminder_enabled,
                "reminder_days_before": application.reminder_days_before,
                "reminder_schedule": application.reminder_schedule or [14, 7, 3, 1, 0],
            }
            if application
            else None
        ),
    }


def _ics_escape(val: str) -> str:
    return (
        (val or "")
        .replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def _upsert_calendar_event_for_opportunity(
    db: Session,
    user_id: str,
    opp: Opportunity,
    ev_date: date,
    event_type: str = "deadline",
    title: str = "",
    event_time: str = "",
    description: str = "",
) -> CalendarEvent:
    ev = (
        db.query(CalendarEvent)
        .filter_by(user_id=user_id, opportunity_id=opp.id, event_type=event_type)
        .first()
    )
    resolved_title = title.strip() or (
        f"Deadline: {opp.title}" if event_type == "deadline" else opp.title
    )
    resolved_desc = description.strip() or f"{opp.organization} — {opp.eligibility[:220]}"
    if ev:
        ev.title = resolved_title
        ev.event_date = ev_date
        ev.event_time = event_time
        ev.description = resolved_desc
        ev.source_url = opp.official_url
        ev.synced_from_opportunity = True
    else:
        ev = CalendarEvent(
            user_id=user_id,
            opportunity_id=opp.id,
            title=resolved_title,
            event_type=event_type,
            event_date=ev_date,
            event_time=event_time,
            description=resolved_desc,
            source_url=opp.official_url,
            synced_from_opportunity=True,
        )
        db.add(ev)
    db.flush()
    return ev


@router.get("/categories")
def opportunity_categories(db: Session = Depends(get_db)):
    active_rows = db.query(Opportunity).filter(Opportunity.status == "active").all()
    counts: dict[str, int] = {}
    for row in active_rows:
        counts[row.opportunity_type] = counts.get(row.opportunity_type, 0) + 1
    return {
        "categories": [
            {"code": code, "label": label, "count": counts.get(code, 0)}
            for code, label in OPPORTUNITY_CATEGORIES
        ],
        "total_active": len(active_rows),
        "data_integrity_note": (
            "Official portal entries do not invent annual dates; teachers and institutions "
            "may publish dated college events, workshops, and notifications directly."
        ),
    }


@router.get("")
def discover_opportunities(
    opportunity_type: str = "",
    domain: str = "",
    country: str = "",
    education_level: str = "",
    source_type: str = "",
    q: str = "",
    bookmarked_only: bool = False,
    include_archived: bool = False,
    has_deadline: bool = False,
    upcoming_days: int = 0,
    sort: str = "relevance",
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(Opportunity)
    if not include_archived:
        query = query.filter(Opportunity.status == "active")
    if opportunity_type:
        query = query.filter(Opportunity.opportunity_type == opportunity_type)
    if source_type:
        query = query.filter(Opportunity.source_type == source_type)
    if country.strip():
        query = query.filter(Opportunity.country.ilike(f"%{country.strip()}%"))
    if q.strip():
        like = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Opportunity.title.ilike(like),
                Opportunity.organization.ilike(like),
                Opportunity.description.ilike(like),
                Opportunity.eligibility.ilike(like),
            )
        )

    rows = query.all()
    bookmarks = {
        b.opportunity_id
        for b in db.query(OpportunityBookmark).filter_by(user_id=user.id).all()
    }
    apps = {
        a.opportunity_id: a
        for a in db.query(OpportunityApplication).filter_by(user_id=user.id).all()
    }

    profile = (
        db.query(StudentProfile).filter_by(user_id=user.id).first()
        if user.role == "student"
        else None
    )
    active_rm = (
        db.query(Roadmap).filter_by(student_id=user.id, status="active").first()
        if user.role == "student"
        else None
    )
    active_domain = ""
    if active_rm:
        from app.models.career_models import CareerPathway

        pw = db.query(CareerPathway).filter_by(code=active_rm.pathway_code).first()
        active_domain = pw.domain_code if pw else ""

    today = date.today()
    items = []
    for o in rows:
        if domain and domain not in (o.domain_tags or []):
            continue
        if education_level and (o.education_levels or []) and education_level not in (o.education_levels or []):
            continue
        if bookmarked_only and o.id not in bookmarks:
            continue
        app = apps.get(o.id)
        eff_dl = (app.custom_deadline if app and app.custom_deadline else None) or o.application_deadline
        if has_deadline and not eff_dl:
            continue
        if upcoming_days > 0:
            if not eff_dl or eff_dl < today or eff_dl > today + timedelta(days=upcoming_days):
                continue

        score, reasons = _compute_relevance(o, profile, active_domain)
        items.append(
            _serialize_opp(
                o,
                is_bookmarked=(o.id in bookmarks),
                application=app,
                relevance_score=score,
                match_reasons=reasons,
                current_user_id=user.id,
                current_user_role=user.role,
            )
        )

    if sort == "deadline":
        items.sort(key=lambda x: (x["effective_deadline"] is None, x["effective_deadline"] or "9999-12-31", x["title"]))
    elif sort == "verified":
        items.sort(key=lambda x: (x["last_verified_date"] or "", x["title"]), reverse=True)
    elif sort == "title":
        items.sort(key=lambda x: x["title"].lower())
    else:
        items.sort(key=lambda x: (-x["relevance_score"], x["effective_deadline"] is None, x["effective_deadline"] or "9999-12-31", x["title"]))

    return {
        "total": len(items),
        "opportunities": items,
    }


@router.get("/my/tracked")
def my_tracked_opportunities(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    bookmarks = db.query(OpportunityBookmark).filter_by(user_id=user.id).all()
    apps = db.query(OpportunityApplication).filter_by(user_id=user.id).all()
    bm_ids = {b.opportunity_id for b in bookmarks}
    app_map = {a.opportunity_id: a for a in apps}
    all_ids = bm_ids | set(app_map.keys())
    if not all_ids:
        return {"bookmarked": [], "applications": [], "counts": {}}

    opps = db.query(Opportunity).filter(Opportunity.id.in_(all_ids)).all()
    opp_map = {o.id: o for o in opps}
    bookmarked_list = []
    app_list = []
    counts: dict[str, int] = {}
    for oid in all_ids:
        o = opp_map.get(oid)
        if not o:
            continue
        ser = _serialize_opp(
            o,
            is_bookmarked=(oid in bm_ids),
            application=app_map.get(oid),
            current_user_id=user.id,
            current_user_role=user.role,
        )
        if oid in bm_ids:
            bookmarked_list.append(ser)
        if oid in app_map:
            st = app_map[oid].status
            counts[st] = counts.get(st, 0) + 1
            app_list.append(ser)

    app_list.sort(key=lambda x: (x["effective_deadline"] is None, x["effective_deadline"] or "9999-12-31"))
    return {
        "bookmarked": bookmarked_list,
        "applications": app_list,
        "counts": counts,
    }


@router.get("/reminders")
def get_deadline_reminders(
    days_ahead: int = 30,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    today = date.today()
    limit_date = today + timedelta(days=max(1, min(180, days_ahead)))
    apps = db.query(OpportunityApplication).filter_by(user_id=user.id, reminder_enabled=True).all()
    bm_ids = {b.opportunity_id for b in db.query(OpportunityBookmark).filter_by(user_id=user.id).all()}
    app_map = {a.opportunity_id: a for a in apps}
    target_ids = bm_ids | set(app_map.keys())
    if not target_ids:
        return {"reminders": []}

    opps = db.query(Opportunity).filter(Opportunity.id.in_(target_ids), Opportunity.status == "active").all()
    reminders = []
    for o in opps:
        app = app_map.get(o.id)
        if app and app.status in {"rejected", "withdrawn", "accepted"}:
            continue
        eff_dl = (app.custom_deadline if app and app.custom_deadline else None) or o.application_deadline
        if not eff_dl:
            continue
        days_left = (eff_dl - today).days
        if 0 <= days_left <= (limit_date - today).days:
            threshold = app.reminder_days_before if app else 7
            reminders.append({
                "opportunity_id": o.id,
                "title": o.title,
                "organization": o.organization,
                "opportunity_type": o.opportunity_type,
                "deadline": eff_dl.isoformat(),
                "days_left": days_left,
                "urgency": "urgent" if days_left <= threshold else "upcoming",
                "status": app.status if app else "bookmarked",
                "official_url": o.official_url,
                "next_step": app.next_step if app else "",
            })
    reminders.sort(key=lambda r: r["days_left"])
    return {"reminders": reminders}


@router.post("/reminders/sync")
def sync_deadline_notifications(
    days_ahead: int = 30,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    data = get_deadline_reminders(days_ahead=days_ahead, user=user, db=db)
    created = 0
    for rem in data["reminders"]:
        notif_title = f"Deadline in {rem['days_left']}d: {rem['title']}"
        exists = (
            db.query(Notification)
            .filter_by(user_id=user.id, category="opportunity", title=notif_title)
            .first()
        )
        if not exists:
            db.add(
                Notification(
                    user_id=user.id,
                    category="opportunity",
                    title=notif_title,
                    body=f"{rem['organization']} — Due {rem['deadline']}. Verify details on official portal.",
                    link_url="/opportunities",
                )
            )
            created += 1
    db.commit()
    return {"reminders_found": len(data["reminders"]), "notifications_created": created}


@router.get("/calendar")
def get_unified_calendar(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    events = []
    # 1. Explicitly synced opportunity calendar events
    cal_rows = (
        db.query(CalendarEvent)
        .filter_by(user_id=user.id)
        .order_by(CalendarEvent.event_date.asc())
        .all()
    )
    for ev in cal_rows:
        events.append({
            "id": ev.id,
            "source": "opportunity_sync" if ev.synced_from_opportunity else "custom",
            "opportunity_id": ev.opportunity_id,
            "title": ev.title,
            "event_type": ev.event_type,
            "event_date": ev.event_date.isoformat(),
            "event_time": ev.event_time,
            "description": ev.description,
            "source_url": ev.source_url,
        })

    # 2. Student academic subject exam dates
    if user.role == "student":
        subjects = (
            db.query(AcademicSubject)
            .filter(AcademicSubject.student_id == user.id, AcademicSubject.exam_date != None)
            .all()
        )
        for s in subjects:
            events.append({
                "id": f"subj-{s.id}",
                "source": "academic_exam",
                "opportunity_id": None,
                "title": f"Exam: {s.name}",
                "event_type": "exam",
                "event_date": s.exam_date.isoformat(),
                "event_time": "",
                "description": s.syllabus_summary or f"Scheduled academic exam for {s.name}",
                "source_url": "",
            })

    events.sort(key=lambda e: (e["event_date"], e["title"]))
    return {"events": events}


@router.get("/calendar/export.ics")
def export_calendar_ics(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cal = get_unified_calendar(user=user, db=db)
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Project ZENO//Opportunity & Exam Calendar//EN",
        "CALSCALE:GREGORIAN",
        "X-WR-CALNAME:ZENO Deadlines & Exams",
    ]
    now_stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    for ev in cal["events"]:
        dt_str = ev["event_date"].replace("-", "")
        lines.extend([
            "BEGIN:VEVENT",
            f"UID:{ev['id']}@zeno.education",
            f"DTSTAMP:{now_stamp}",
            f"DTSTART;VALUE=DATE:{dt_str}",
            f"SUMMARY:{_ics_escape(ev['title'])}",
            f"DESCRIPTION:{_ics_escape(ev['description'] + (' | Official: ' + ev['source_url'] if ev['source_url'] else ''))}",
        ])
        if ev["source_url"]:
            lines.append(f"URL:{ev['source_url']}")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    ics_body = "\r\n".join(lines) + "\r\n"
    return Response(
        content=ics_body,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="zeno-deadlines.ics"'},
    )


@router.post("/discover/refresh")
def refresh_opportunity_discovery(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Honest discovery refresh summary.

    Automated web scraping of external government portals is intentionally NOT
    fabricated or spoofed; returns verified registry health and instructions.
    """
    active = db.query(Opportunity).filter_by(status="active").count()
    official = db.query(Opportunity).filter_by(status="active", source_type="official_portal").count()
    inst = db.query(Opportunity).filter(
        Opportunity.status == "active",
        Opportunity.source_type.in_(["teacher", "institution"]),
    ).count()
    return {
        "source_status": "verified_registry",
        "total_active": active,
        "official_portals": official,
        "institution_published": inst,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "notice": (
            "ZENO serves verified official portals and teacher/institution-published opportunities. "
            "Automated scraping of external government portals is not enabled by default to avoid "
            "unverified or stale dates; always verify current-cycle deadlines on the linked official portal."
        ),
    }


@router.get("/published/mine")
def list_my_published(
    user: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
):
    q = db.query(Opportunity)
    if user.role == "teacher":
        q = q.filter_by(published_by_id=user.id)
    elif user.institution_id:
        q = q.filter(
            or_(
                Opportunity.institution_id == user.institution_id,
                Opportunity.published_by_id == user.id,
            )
        )
    rows = q.order_by(Opportunity.created_at.desc()).all()
    return [
        _serialize_opp(o, current_user_id=user.id, current_user_role=user.role)
        for o in rows
    ]


@router.post("", status_code=status.HTTP_201_CREATED)
def publish_opportunity(
    payload: OpportunityCreateIn,
    user: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
):
    opp_type = payload.opportunity_type.strip().lower()
    if opp_type not in VALID_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid opportunity_type. Choose from: {', '.join(sorted(VALID_TYPES))}",
        )
    clean_url = _validate_url(payload.official_url)
    if db.query(Opportunity).filter_by(official_url=clean_url).first():
        raise HTTPException(
            status_code=409,
            detail="An opportunity with this official URL already exists in ZENO.",
        )

    deadline_note = payload.deadline_note.strip()
    if not deadline_note:
        deadline_note = (
            f"Apply by {payload.application_deadline.isoformat()}"
            if payload.application_deadline
            else "Verify current deadline on official portal"
        )

    opp = Opportunity(
        title=payload.title.strip(),
        organization=payload.organization.strip(),
        opportunity_type=opp_type,
        country=payload.country.strip() or "India",
        domain_tags=payload.domain_tags,
        education_levels=payload.education_levels,
        description=payload.description.strip(),
        eligibility=payload.eligibility.strip(),
        required_qualifications=payload.required_qualifications.strip(),
        benefits=payload.benefits.strip(),
        fee_or_stipend=payload.fee_or_stipend.strip(),
        location_or_mode=payload.location_or_mode.strip() or "Online",
        application_deadline=payload.application_deadline,
        event_date=payload.event_date,
        deadline_note=deadline_note,
        is_recurring=payload.is_recurring,
        official_url=clean_url,
        source_name=payload.source_name.strip() or f"{payload.organization.strip()} ({user.full_name})",
        source_type="institution" if user.role == "admin" else "teacher",
        verification_status="institution_published" if user.role == "admin" else "teacher_published",
        status="active",
        published_by_id=user.id,
        institution_id=user.institution_id,
        last_verified_date=date.today().isoformat(),
    )
    db.add(opp)
    db.flush()

    notified = 0
    if payload.notify_enrolled_students:
        student_ids: set[str] = set()
        if user.role == "teacher":
            classes = db.query(Classroom).filter_by(teacher_id=user.id).all()
            c_ids = [c.id for c in classes]
            if c_ids:
                for enr in db.query(ClassroomEnrollment).filter(ClassroomEnrollment.classroom_id.in_(c_ids)).all():
                    student_ids.add(enr.student_id)
        elif user.role == "admin" and user.institution_id:
            for st in db.query(User).filter_by(institution_id=user.institution_id, role="student", is_active=True).all():
                student_ids.add(st.id)

        for sid in student_ids:
            db.add(
                Notification(
                    user_id=sid,
                    category="opportunity",
                    title=f"New {opp_type.replace('_', ' ')}: {opp.title}",
                    body=f"Published by {opp.organization}. {opp.deadline_note}",
                    link_url="/opportunities",
                )
            )
            notified += 1

    db.commit()
    db.refresh(opp)
    log_audit(
        db,
        actor_id=user.id,
        actor_role=user.role,
        institution_id=user.institution_id,
        action="opportunity.publish",
        target_type="opportunity",
        target_id=opp.id,
        details={"opportunity_type": opp.opportunity_type, "notified_students": notified},
    )
    out = _serialize_opp(opp, current_user_id=user.id, current_user_role=user.role)
    out["notified_students"] = notified
    return out


@router.get("/{opp_id}")
def get_opportunity_detail(
    opp_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    opp = db.get(Opportunity, opp_id)
    if not opp:
        raise HTTPException(status_code=404, detail="Opportunity not found.")
    bm = db.query(OpportunityBookmark).filter_by(user_id=user.id, opportunity_id=opp.id).first()
    app = db.query(OpportunityApplication).filter_by(user_id=user.id, opportunity_id=opp.id).first()
    return _serialize_opp(
        opp,
        is_bookmarked=bool(bm),
        application=app,
        current_user_id=user.id,
        current_user_role=user.role,
    )


@router.patch("/{opp_id}")
def update_opportunity(
    opp_id: str,
    payload: OpportunityUpdateIn,
    user: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
):
    opp = db.get(Opportunity, opp_id)
    if not opp:
        raise HTTPException(status_code=404, detail="Opportunity not found.")
    if opp.source_type == "official_portal" and user.role != "admin":
        raise HTTPException(status_code=403, detail="Official registry portals can only be modified by administrators.")
    if user.role == "teacher" and opp.published_by_id != user.id:
        raise HTTPException(status_code=403, detail="You can only edit opportunities you published.")
    if user.role == "admin" and user.institution_id and opp.institution_id and opp.institution_id != user.institution_id:
        raise HTTPException(status_code=403, detail="Cannot edit an opportunity owned by another institution.")

    updates = payload.model_dump(exclude_unset=True)
    if "opportunity_type" in updates and updates["opportunity_type"] is not None:
        if updates["opportunity_type"] not in VALID_TYPES:
            raise HTTPException(status_code=400, detail="Invalid opportunity_type.")
    if "official_url" in updates and updates["official_url"] is not None:
        updates["official_url"] = _validate_url(updates["official_url"])
    if "status" in updates and updates["status"] not in {"active", "archived", "draft"}:
        raise HTTPException(status_code=400, detail="Invalid status.")

    for k, v in updates.items():
        setattr(opp, k, v)
    opp.last_verified_date = date.today().isoformat()
    db.commit()
    db.refresh(opp)
    log_audit(db, actor_id=user.id, actor_role=user.role, action="opportunity.update", target_type="opportunity", target_id=opp.id)
    return _serialize_opp(opp, current_user_id=user.id, current_user_role=user.role)


@router.delete("/{opp_id}")
def delete_opportunity(
    opp_id: str,
    user: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
):
    opp = db.get(Opportunity, opp_id)
    if not opp:
        raise HTTPException(status_code=404, detail="Opportunity not found.")
    if opp.source_type == "official_portal":
        raise HTTPException(status_code=403, detail="Official registry portals cannot be deleted; archive them instead.")
    if user.role == "teacher" and opp.published_by_id != user.id:
        raise HTTPException(status_code=403, detail="You can only delete opportunities you published.")
    db.delete(opp)
    db.commit()
    log_audit(db, actor_id=user.id, actor_role=user.role, action="opportunity.delete", target_type="opportunity", target_id=opp_id)
    return {"status": "deleted"}


@router.post("/{opp_id}/bookmark")
def bookmark_opportunity(
    opp_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not db.get(Opportunity, opp_id):
        raise HTTPException(status_code=404, detail="Opportunity not found.")
    existing = db.query(OpportunityBookmark).filter_by(user_id=user.id, opportunity_id=opp_id).first()
    if not existing:
        db.add(OpportunityBookmark(user_id=user.id, opportunity_id=opp_id))
        db.commit()
    return {"opportunity_id": opp_id, "bookmarked": True}


@router.delete("/{opp_id}/bookmark")
def unbookmark_opportunity(
    opp_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    existing = db.query(OpportunityBookmark).filter_by(user_id=user.id, opportunity_id=opp_id).first()
    if existing:
        db.delete(existing)
        db.commit()
    return {"opportunity_id": opp_id, "bookmarked": False}


@router.put("/{opp_id}/application")
def upsert_application(
    opp_id: str,
    payload: ApplicationUpsertIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    opp = db.get(Opportunity, opp_id)
    if not opp:
        raise HTTPException(status_code=404, detail="Opportunity not found.")
    if payload.status not in VALID_APP_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid application status. Choose from: {', '.join(sorted(VALID_APP_STATUSES))}",
        )
    app = db.query(OpportunityApplication).filter_by(user_id=user.id, opportunity_id=opp_id).first()
    now = datetime.now(timezone.utc)
    clean_schedule = sorted({int(x) for x in (payload.reminder_schedule or [14, 7, 3, 1, 0]) if 0 <= int(x) <= 90}, reverse=True)
    old_status = app.status if app else ""
    if not app:
        app = OpportunityApplication(
            user_id=user.id,
            opportunity_id=opp_id,
            status=payload.status,
            application_url=payload.application_url.strip() or opp.official_url,
            application_ref=payload.application_ref.strip(),
            applied_at=now if payload.status == "applied" else None,
            custom_deadline=payload.custom_deadline,
            interview_date=payload.interview_date,
            notes=payload.notes.strip(),
            next_step=payload.next_step.strip(),
            result_note=payload.result_note.strip(),
            reminder_enabled=payload.reminder_enabled,
            reminder_days_before=payload.reminder_days_before,
            reminder_schedule=clean_schedule,
        )
        db.add(app)
        db.flush()
    else:
        app.status = payload.status
        if payload.application_url.strip():
            app.application_url = payload.application_url.strip()
        app.application_ref = payload.application_ref.strip()
        if payload.status == "applied" and not app.applied_at:
            app.applied_at = now
        app.custom_deadline = payload.custom_deadline
        app.interview_date = payload.interview_date
        app.notes = payload.notes.strip()
        app.next_step = payload.next_step.strip()
        app.result_note = payload.result_note.strip()
        app.reminder_enabled = payload.reminder_enabled
        app.reminder_days_before = payload.reminder_days_before
        app.reminder_schedule = clean_schedule
        db.flush()

    if old_status != payload.status:
        db.add(
            OpportunityStatusHistory(
                application_id=app.id,
                user_id=user.id,
                opportunity_id=opp_id,
                old_status=old_status,
                new_status=payload.status,
                note=payload.next_step.strip()[:240],
            )
        )

    eff_dl = payload.custom_deadline or opp.application_deadline
    if payload.sync_to_calendar and eff_dl:
        _upsert_calendar_event_for_opportunity(db, user.id, opp, eff_dl, event_type="deadline")
    if payload.sync_to_calendar and payload.interview_date:
        _upsert_calendar_event_for_opportunity(
            db, user.id, opp, payload.interview_date, event_type="interview", title=f"Interview: {opp.title}"
        )

    db.commit()
    db.refresh(app)
    out = _serialize_opp(
        opp,
        is_bookmarked=bool(db.query(OpportunityBookmark).filter_by(user_id=user.id, opportunity_id=opp_id).first()),
        application=app,
        current_user_id=user.id,
        current_user_role=user.role,
    )
    hist = (
        db.query(OpportunityStatusHistory)
        .filter_by(application_id=app.id)
        .order_by(OpportunityStatusHistory.created_at.desc())
        .limit(10)
        .all()
    )
    out["status_history"] = [
        {"old_status": h.old_status, "new_status": h.new_status, "note": h.note, "created_at": h.created_at.isoformat()}
        for h in hist
    ]
    return out


@router.get("/{opp_id}/history")
def application_history(
    opp_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(OpportunityStatusHistory)
        .filter_by(user_id=user.id, opportunity_id=opp_id)
        .order_by(OpportunityStatusHistory.created_at.desc())
        .all()
    )
    return [
        {"old_status": h.old_status, "new_status": h.new_status, "note": h.note, "created_at": h.created_at.isoformat()}
        for h in rows
    ]


@router.delete("/{opp_id}/application")
def remove_application(
    opp_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    app = db.query(OpportunityApplication).filter_by(user_id=user.id, opportunity_id=opp_id).first()
    if app:
        db.delete(app)
        db.commit()
    return {"opportunity_id": opp_id, "removed": True}


@router.post("/{opp_id}/calendar-sync")
def sync_opportunity_to_calendar(
    opp_id: str,
    payload: CalendarSyncIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    opp = db.get(Opportunity, opp_id)
    if not opp:
        raise HTTPException(status_code=404, detail="Opportunity not found.")
    ev_date = payload.event_date or opp.application_deadline or opp.event_date
    if not ev_date:
        raise HTTPException(
            status_code=400,
            detail="This opportunity is rolling/annual without a fixed date yet. Provide the verified date from the official portal to add it to your calendar.",
        )
    ev = _upsert_calendar_event_for_opportunity(
        db,
        user.id,
        opp,
        ev_date,
        event_type=payload.event_type or "deadline",
        title=payload.title,
        event_time=payload.event_time,
        description=payload.description,
    )
    db.commit()
    db.refresh(ev)
    return {
        "id": ev.id,
        "opportunity_id": ev.opportunity_id,
        "title": ev.title,
        "event_type": ev.event_type,
        "event_date": ev.event_date.isoformat(),
        "source_url": ev.source_url,
    }
