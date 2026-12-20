from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse, PlainTextResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_role
from app.models.core_models import Notification, User
from app.models.ecosystem_models import AcademicRecord, PortfolioItem, Resume
from app.models.learning_models import SkillProficiency
from app.services.resume_service import (
    build_resume_snapshot,
    render_resume_docx,
    render_resume_html,
    render_resume_markdown,
)

router = APIRouter(prefix="/portfolio", tags=["portfolio"])


class PortfolioItemIn(BaseModel):
    item_type: str = "project"  # project|certification|achievement|internship|competition|publication|volunteer|leadership
    title: str = Field(min_length=2, max_length=200)
    organization: str = ""
    description: str = ""
    highlights: list[str] = []
    skills: list[str] = []
    url: str = ""
    start_date: str = ""
    end_date: str = ""


class GenerateResumeIn(BaseModel):
    title: str = "Primary Resume"
    template: str = "ats_one_page"  # ats_one_page|technical|academic|internship|international|teaching|management|research
    summary: str = ""
    included_item_ids: list[str] = []
    approve: bool = False


@router.post("/sync-verified")
def sync_verified_achievements(
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    """Collect strictly verified records (teacher-graded marks & >=70% assessed skills)
    into portfolio suggestions without ever converting incomplete tasks.
    """
    existing_titles = {
        r[0].lower() for r in db.query(PortfolioItem.title).filter_by(student_id=user.id).all()
    }
    added = 0
    profs = (
        db.query(SkillProficiency)
        .filter(
            SkillProficiency.student_id == user.id,
            SkillProficiency.evidence_count > 0,
            SkillProficiency.proficiency_score >= 70,
        )
        .all()
    )
    for p in profs:
        title = f"Verified Competency: {p.competency_name or p.competency_code}"
        if title.lower() in existing_titles:
            continue
        db.add(
            PortfolioItem(
                student_id=user.id,
                item_type="achievement",
                title=title,
                organization="ZENO Skill Intelligence",
                description=f"Demonstrated {int(p.proficiency_score)}% ({p.level}) across {p.evidence_count} assessment attempt(s).",
                skills=[p.competency_name or p.competency_code],
                provenance="assessment_verified",
                verification_status="verified",
            )
        )
        existing_titles.add(title.lower())
        added += 1

    teacher_recs = (
        db.query(AcademicRecord)
        .filter(
            AcademicRecord.student_id == user.id,
            AcademicRecord.provenance.in_(["teacher_submitted", "institution_verified", "officially_verified"]),
            AcademicRecord.score != None,
        )
        .all()
    )
    for rec in teacher_recs:
        if not rec.max_score or (rec.score / rec.max_score) < 0.75:
            continue
        title = f"Verified Academic Honor: {rec.title}"
        if title.lower() in existing_titles:
            continue
        db.add(
            PortfolioItem(
                student_id=user.id,
                item_type="achievement",
                title=title,
                organization=rec.subject_name,
                description=f"Teacher/institution verified score: {rec.score}/{rec.max_score}.",
                skills=[rec.subject_name],
                provenance=rec.provenance,
                verification_status="verified",
            )
        )
        existing_titles.add(title.lower())
        added += 1

    if added:
        db.add(
            Notification(
                user_id=user.id,
                category="resume",
                title="Verified achievements synced",
                body=f"Added {added} verified achievement(s) to your portfolio.",
                link_url="/portfolio",
            )
        )
    db.commit()
    return {"added_count": added}


@router.get("/items")
def list_items(user: User = Depends(require_role("student")), db: Session = Depends(get_db)):
    rows = db.query(PortfolioItem).filter_by(student_id=user.id).order_by(PortfolioItem.created_at.desc()).all()
    return [
        {
            "id": it.id,
            "item_type": it.item_type,
            "title": it.title,
            "organization": it.organization,
            "description": it.description,
            "highlights": it.highlights or [],
            "skills": it.skills or [],
            "url": it.url,
            "start_date": it.start_date,
            "end_date": it.end_date,
            "provenance": it.provenance,
            "verification_status": it.verification_status,
        }
        for it in rows
    ]


@router.post("/items", status_code=201)
def create_item(payload: PortfolioItemIn, user: User = Depends(require_role("student")), db: Session = Depends(get_db)):
    it = PortfolioItem(
        student_id=user.id,
        provenance="self_reported",
        verification_status="unverified",
        **payload.model_dump(),
    )
    db.add(it)
    db.add(
        Notification(
            user_id=user.id,
            category="resume",
            title="Portfolio updated",
            body=f"'{it.title}' is ready to include in your next resume version.",
            link_url="/portfolio",
        )
    )
    db.commit()
    db.refresh(it)
    return {"id": it.id, "title": it.title, "item_type": it.item_type, "provenance": it.provenance}


@router.delete("/items/{item_id}")
def delete_item(item_id: str, user: User = Depends(require_role("student")), db: Session = Depends(get_db)):
    it = db.query(PortfolioItem).filter_by(id=item_id, student_id=user.id).first()
    if not it:
        raise HTTPException(status_code=404, detail="Portfolio item not found.")
    db.delete(it)
    db.commit()
    return {"status": "deleted"}


@router.get("/resumes")
def list_resumes(user: User = Depends(require_role("student")), db: Session = Depends(get_db)):
    rows = db.query(Resume).filter_by(student_id=user.id).order_by(Resume.updated_at.desc()).all()
    return [
        {
            "id": r.id,
            "title": r.title,
            "template": r.template,
            "summary": r.summary,
            "included_item_ids": r.included_item_ids or [],
            "approved_at": r.approved_at.isoformat() if r.approved_at else None,
            "snapshot_data": r.snapshot_data or {},
            "updated_at": r.updated_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/resumes/generate", status_code=201)
def generate_resume(
    payload: GenerateResumeIn,
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    snapshot = build_resume_snapshot(
        db, user, summary=payload.summary, included_item_ids=payload.included_item_ids or None
    )
    r = Resume(
        student_id=user.id,
        title=payload.title.strip() or "Primary Resume",
        template=payload.template,
        summary=payload.summary,
        included_item_ids=payload.included_item_ids,
        snapshot_data=snapshot,
        approved_at=datetime.now(timezone.utc) if payload.approve else None,
    )
    db.add(r)
    db.commit()
    db.refresh(r)
    return {
        "id": r.id,
        "title": r.title,
        "template": r.template,
        "approved_at": r.approved_at.isoformat() if r.approved_at else None,
        "snapshot_data": r.snapshot_data,
    }


@router.get("/resumes/{resume_id}/export")
def export_resume(
    resume_id: str,
    format: str = "html",
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    r = db.query(Resume).filter_by(id=resume_id, student_id=user.id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Resume not found.")
    snap = r.snapshot_data or build_resume_snapshot(db, user, summary=r.summary)
    fmt = format.lower()
    if fmt == "json":
        return snap
    if fmt == "md":
        return PlainTextResponse(
            render_resume_markdown(snap),
            headers={"Content-Disposition": f'attachment; filename="{r.title.replace(" ", "_")}.md"'},
        )
    if fmt == "docx":
        data = render_resume_docx(snap)
        return Response(
            content=data,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": f'attachment; filename="{r.title.replace(" ", "_")}.docx"'},
        )
    return HTMLResponse(render_resume_html(snap))
