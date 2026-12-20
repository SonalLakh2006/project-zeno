from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.audit import log_audit
from app.core.database import get_db
from app.core.deps import get_current_user, require_role
from app.models.career_models import CareerPathway, EducationDomain, Roadmap, RoadmapMilestone
from app.models.core_models import User
from app.services.career_engine import (
    activate_roadmap,
    generate_draft_roadmap,
    get_prerequisite_graph,
    match_pathway_from_text,
)

router = APIRouter(prefix="/careers", tags=["careers"])


class DraftRoadmapIn(BaseModel):
    query: str = ""
    pathway_code: str = ""
    current_position: str = ""


class MilestoneStatusIn(BaseModel):
    status: str  # not_started|in_progress|completed


def _serialize_roadmap(rm: Roadmap, pathway: CareerPathway | None = None) -> dict:
    total = len(rm.milestones)
    done = sum(1 for m in rm.milestones if m.status == "completed")
    return {
        "id": rm.id,
        "pathway_code": rm.pathway_code,
        "title": rm.title,
        "current_position": rm.current_position,
        "readiness_score": rm.readiness_score,
        "status": rm.status,
        "estimated_total_weeks": rm.estimated_total_weeks,
        "progress_percent": int(round((done / total) * 100)) if total else 0,
        "change_summary": rm.change_summary or {},
        "official_sources": pathway.official_sources if pathway else [],
        "eligibility_summary": pathway.eligibility_summary if pathway else "",
        "required_exams": pathway.required_exams if pathway else [],
        "alternative_pathways": pathway.alternative_pathways if pathway else [],
        "potential_obstacles": pathway.potential_obstacles if pathway else [],
        "milestones": [
            {
                "id": m.id,
                "stage_order": m.stage_order,
                "stage_title": m.stage_title,
                "title": m.title,
                "description": m.description,
                "competency_code": m.competency_code,
                "milestone_type": m.milestone_type,
                "status": m.status,
                "estimated_hours": m.estimated_hours,
                "due_date": m.due_date.isoformat() if m.due_date else None,
                "prerequisites": m.prerequisites or [],
                "resources": m.resources or [],
            }
            for m in rm.milestones
        ],
    }


@router.get("/domains")
def list_domains(db: Session = Depends(get_db)):
    domains = db.query(EducationDomain).order_by(EducationDomain.display_order).all()
    return [
        {
            "code": d.code,
            "name": d.name,
            "description": d.description,
            "icon": d.icon,
            "systems": [
                {
                    "code": s.code,
                    "name": s.name,
                    "country": s.country,
                    "streams_or_branches": s.streams_or_branches or [],
                    "typical_subjects": s.typical_subjects or [],
                }
                for s in d.systems
            ],
        }
        for d in domains
    ]


@router.get("/pathways")
def list_pathways(domain: str = "", q: str = "", db: Session = Depends(get_db)):
    query = db.query(CareerPathway)
    if domain:
        query = query.filter(CareerPathway.domain_code == domain)
    rows = query.all()
    if q.strip():
        ql = q.lower().strip()
        rows = [
            p
            for p in rows
            if ql in p.title.lower()
            or ql in p.summary.lower()
            or any(ql in kw.lower() for kw in (p.keywords or []))
        ]
    return [
        {
            "code": p.code,
            "title": p.title,
            "domain_code": p.domain_code,
            "country": p.country,
            "summary": p.summary,
            "eligibility_summary": p.eligibility_summary,
            "required_exams": p.required_exams or [],
            "estimated_months": p.estimated_months,
            "stage_count": len(p.stages),
        }
        for p in rows
    ]


@router.get("/pathways/{code}")
def get_pathway(code: str, db: Session = Depends(get_db)):
    p = db.query(CareerPathway).filter_by(code=code).first()
    if not p:
        raise HTTPException(status_code=404, detail="Career pathway not found.")
    return {
        "code": p.code,
        "title": p.title,
        "domain_code": p.domain_code,
        "country": p.country,
        "summary": p.summary,
        "eligibility_summary": p.eligibility_summary,
        "required_qualifications": p.required_qualifications or [],
        "required_exams": p.required_exams or [],
        "required_subjects": p.required_subjects or [],
        "alternative_pathways": p.alternative_pathways or [],
        "potential_obstacles": p.potential_obstacles or [],
        "official_sources": p.official_sources or [],
        "estimated_months": p.estimated_months,
        "stages": [
            {
                "stage_order": s.stage_order,
                "title": s.title,
                "description": s.description,
                "estimated_weeks": s.estimated_weeks,
                "competency_codes": s.competency_codes or [],
                "milestones": s.milestones or [],
                "projects": s.projects or [],
                "exams": s.exams or [],
            }
            for s in p.stages
        ],
    }


@router.get("/competencies/{code}/graph")
def competency_graph(code: str, db: Session = Depends(get_db)):
    return get_prerequisite_graph(db, code)


@router.post("/roadmaps/draft")
def draft_roadmap(
    payload: DraftRoadmapIn,
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    lookup = payload.pathway_code.strip() or payload.query.strip()
    pathway = match_pathway_from_text(db, lookup)
    if not pathway:
        raise HTTPException(
            status_code=404,
            detail="Could not match that ambition to a structured pathway yet. Try browsing available pathways or ask ZENO AI Mentor.",
        )
    rm = generate_draft_roadmap(db, user.id, pathway, current_position=payload.current_position)
    return _serialize_roadmap(rm, pathway)


@router.post("/roadmaps/{roadmap_id}/activate")
def commit_roadmap(
    roadmap_id: str,
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    rm = activate_roadmap(db, user.id, roadmap_id)
    if not rm:
        raise HTTPException(status_code=404, detail="Draft roadmap not found.")
    pathway = db.query(CareerPathway).filter_by(code=rm.pathway_code).first()
    log_audit(db, actor_id=user.id, actor_role=user.role, action="roadmap.activate", target_type="roadmap", target_id=rm.id, details={"pathway_code": rm.pathway_code})
    return _serialize_roadmap(rm, pathway)


@router.get("/roadmaps/active")
def get_active_roadmap(
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    rm = db.query(Roadmap).filter_by(student_id=user.id, status="active").first()
    draft = db.query(Roadmap).filter_by(student_id=user.id, status="draft").first()
    pw_active = db.query(CareerPathway).filter_by(code=rm.pathway_code).first() if rm else None
    pw_draft = db.query(CareerPathway).filter_by(code=draft.pathway_code).first() if draft else None
    return {
        "active": _serialize_roadmap(rm, pw_active) if rm else None,
        "draft": _serialize_roadmap(draft, pw_draft) if draft else None,
    }


@router.patch("/milestones/{milestone_id}")
def update_milestone(
    milestone_id: str,
    payload: MilestoneStatusIn,
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    if payload.status not in {"not_started", "in_progress", "completed"}:
        raise HTTPException(status_code=400, detail="Invalid milestone status.")
    ms = (
        db.query(RoadmapMilestone)
        .join(Roadmap, Roadmap.id == RoadmapMilestone.roadmap_id)
        .filter(RoadmapMilestone.id == milestone_id, Roadmap.student_id == user.id)
        .first()
    )
    if not ms:
        raise HTTPException(status_code=404, detail="Milestone not found.")
    ms.status = payload.status
    db.commit()
    return {"id": ms.id, "status": ms.status}
