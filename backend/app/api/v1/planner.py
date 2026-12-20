from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_role
from app.models.career_models import Roadmap
from app.models.core_models import Notification, StudentProfile, User
from app.models.ecosystem_models import AcademicSubject, NewsArticle, Opportunity, OpportunityApplication, OpportunityBookmark, PortfolioItem
from app.models.learning_models import DailyPlan, DailyTask, Recommendation, SkillProficiency, TaskSession
from app.services.planner_engine import generate_daily_plan, update_task_status

router = APIRouter(prefix="/planner", tags=["planner"])

VALID_TASK_STATUSES = {
    "not_started", "in_progress", "completed", "partially_completed", "difficult", "rescheduled"
}


class GeneratePlanIn(BaseModel):
    plan_date: date | None = None
    force_regenerate: bool = True


class TaskUpdateIn(BaseModel):
    status: str
    actual_minutes: int | None = Field(default=None, ge=0, le=600)
    incompletion_reason: str = ""
    checklist: list | None = None


class CustomTaskIn(BaseModel):
    subject: str = "Self-directed"
    title: str = Field(min_length=2, max_length=220)
    learning_objective: str = ""
    why_it_matters: str = ""
    estimated_minutes: int = Field(default=30, ge=5, le=240)
    difficulty: str = "beginner"


class RecRespondIn(BaseModel):
    decision: str  # accepted|rejected


def _serialize_plan(plan: DailyPlan) -> dict:
    done = sum(1 for t in plan.tasks if t.status == "completed")
    total = len(plan.tasks)
    return {
        "id": plan.id,
        "plan_date": plan.plan_date.isoformat(),
        "total_planned_minutes": plan.total_planned_minutes,
        "adaptation_notes": plan.adaptation_notes,
        "generation_metadata": plan.generation_metadata or {},
        "completed_count": done,
        "total_count": total,
        "completion_percent": int(round((done / total) * 100)) if total else 0,
        "tasks": [
            {
                "id": t.id,
                "competency_code": t.competency_code,
                "subject": t.subject,
                "title": t.title,
                "learning_objective": t.learning_objective,
                "why_it_matters": t.why_it_matters,
                "estimated_minutes": t.estimated_minutes,
                "actual_minutes": t.actual_minutes,
                "difficulty": t.difficulty,
                "source_type": t.source_type,
                "status": t.status,
                "incompletion_reason": t.incompletion_reason,
                "adaptation_action": t.adaptation_action,
                "expected_outcome": t.expected_outcome,
                "assessment_criteria": t.assessment_criteria,
                "resources": t.resources or [],
                "checklist": t.checklist or [],
            }
            for t in plan.tasks
        ],
    }


@router.get("/today")
def get_today_plan(
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    plan = generate_daily_plan(db, user.id, date.today(), force_regenerate=False)
    return _serialize_plan(plan)


@router.post("/generate")
def regenerate_plan(
    payload: GeneratePlanIn,
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    target = payload.plan_date or date.today()
    plan = generate_daily_plan(db, user.id, target, force_regenerate=payload.force_regenerate)
    return _serialize_plan(plan)


@router.post("/tasks")
def add_custom_task(
    payload: CustomTaskIn,
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    plan = generate_daily_plan(db, user.id, date.today(), force_regenerate=False)
    task = DailyTask(
        plan_id=plan.id,
        student_id=user.id,
        subject=payload.subject,
        title=payload.title,
        learning_objective=payload.learning_objective or payload.title,
        why_it_matters=payload.why_it_matters or "Self-directed learning priority.",
        estimated_minutes=payload.estimated_minutes,
        difficulty=payload.difficulty,
        source_type="custom",
        priority_order=len(plan.tasks) + 1,
        checklist=[{"text": "Complete task", "done": False}],
    )
    db.add(task)
    plan.total_planned_minutes += payload.estimated_minutes
    db.commit()
    db.refresh(plan)
    return _serialize_plan(plan)


@router.patch("/tasks/{task_id}")
def patch_task(
    task_id: str,
    payload: TaskUpdateIn,
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    if payload.status not in VALID_TASK_STATUSES:
        raise HTTPException(status_code=400, detail="Invalid task status.")
    task = update_task_status(
        db,
        user.id,
        task_id,
        status=payload.status,
        actual_minutes=payload.actual_minutes,
        incompletion_reason=payload.incompletion_reason,
        checklist=payload.checklist,
    )
    if not task:
        raise HTTPException(status_code=404, detail="Task not found.")
    if payload.actual_minutes and payload.actual_minutes > 0:
        db.add(TaskSession(task_id=task.id, student_id=user.id, minutes_spent=payload.actual_minutes))
        db.commit()
    return {"id": task.id, "status": task.status, "actual_minutes": task.actual_minutes}


@router.get("/recommendations")
def list_recommendations(
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(Recommendation)
        .filter_by(student_id=user.id, status="pending")
        .order_by(Recommendation.created_at.desc())
        .limit(10)
        .all()
    )
    return [
        {
            "id": r.id,
            "category": r.category,
            "observation": r.observation,
            "why_it_matters": r.why_it_matters,
            "suggested_action": r.suggested_action,
            "action_payload": r.action_payload or {},
            "status": r.status,
        }
        for r in rows
    ]


@router.post("/recommendations/{rec_id}/respond")
def respond_recommendation(
    rec_id: str,
    payload: RecRespondIn,
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    if payload.decision not in {"accepted", "rejected"}:
        raise HTTPException(status_code=400, detail="Decision must be 'accepted' or 'rejected'.")
    rec = db.query(Recommendation).filter_by(id=rec_id, student_id=user.id).first()
    if not rec:
        raise HTTPException(status_code=404, detail="Recommendation not found.")
    rec.status = payload.decision
    db.commit()
    return {"id": rec.id, "status": rec.status}


@router.get("/dashboard")
def student_dashboard(
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    profile = db.query(StudentProfile).filter_by(user_id=user.id).first()
    today_plan = generate_daily_plan(db, user.id, date.today(), force_regenerate=False)
    active_rm = db.query(Roadmap).filter_by(student_id=user.id, status="active").first()
    upcoming_exams = (
        db.query(AcademicSubject)
        .filter(AcademicSubject.student_id == user.id, AcademicSubject.exam_date != None, AcademicSubject.exam_date >= date.today())
        .order_by(AcademicSubject.exam_date.asc())
        .limit(5)
        .all()
    )
    recent_achievements = (
        db.query(PortfolioItem)
        .filter_by(student_id=user.id)
        .order_by(PortfolioItem.created_at.desc())
        .limit(3)
        .all()
    )
    recs = (
        db.query(Recommendation)
        .filter_by(student_id=user.id, status="pending")
        .order_by(Recommendation.created_at.desc())
        .limit(3)
        .all()
    )
    news = (
        db.query(NewsArticle)
        .order_by(NewsArticle.published_at.desc())
        .limit(4)
        .all()
    )
    weak_skills = (
        db.query(SkillProficiency)
        .filter(SkillProficiency.student_id == user.id, SkillProficiency.evidence_count > 0, SkillProficiency.proficiency_score < 60)
        .all()
    )
    unread_notifs = db.query(Notification).filter_by(user_id=user.id, is_read=False).count()

    # Upcoming tracked opportunity deadlines
    bm_ids = {b.opportunity_id for b in db.query(OpportunityBookmark).filter_by(user_id=user.id).all()}
    apps = {a.opportunity_id: a for a in db.query(OpportunityApplication).filter_by(user_id=user.id).all()}
    tracked_ids = bm_ids | set(apps.keys())
    upcoming_opps = []
    if tracked_ids:
        today_dt = date.today()
        opp_rows = db.query(Opportunity).filter(Opportunity.id.in_(tracked_ids), Opportunity.status == "active").all()
        for o in opp_rows:
            app = apps.get(o.id)
            if app and app.status in {"rejected", "withdrawn", "accepted"}:
                continue
            dl = (app.custom_deadline if app and app.custom_deadline else None) or o.application_deadline
            if dl and dl >= today_dt:
                upcoming_opps.append({
                    "id": o.id,
                    "title": o.title,
                    "organization": o.organization,
                    "opportunity_type": o.opportunity_type,
                    "deadline": dl.isoformat(),
                    "days_left": (dl - today_dt).days,
                    "status": app.status if app else "bookmarked",
                })
        upcoming_opps.sort(key=lambda x: x["deadline"])
        upcoming_opps = upcoming_opps[:5]

    rm_progress = 0
    if active_rm and active_rm.milestones:
        rm_progress = int(round((sum(1 for m in active_rm.milestones if m.status == "completed") / len(active_rm.milestones)) * 100))

    return {
        "career_goal": profile.career_ambition if profile else "",
        "streak_days": profile.current_streak_days if profile else 0,
        "consistency_score": profile.consistency_score if profile else 0,
        "unread_notifications": unread_notifs,
        "today_plan": _serialize_plan(today_plan),
        "active_roadmap": {
            "id": active_rm.id,
            "title": active_rm.title,
            "readiness_score": active_rm.readiness_score,
            "progress_percent": rm_progress,
        } if active_rm else None,
        "upcoming_exams": [
            {"id": s.id, "name": s.name, "exam_date": s.exam_date.isoformat()} for s in upcoming_exams
        ],
        "upcoming_opportunities": upcoming_opps,
        "weak_skills": [
            {"code": w.competency_code, "name": w.competency_name, "score": int(w.proficiency_score)} for w in weak_skills
        ],
        "recent_achievements": [
            {"id": a.id, "title": a.title, "type": a.item_type, "provenance": a.provenance} for a in recent_achievements
        ],
        "recommendations": [
            {"id": r.id, "observation": r.observation, "why_it_matters": r.why_it_matters, "suggested_action": r.suggested_action, "action_payload": r.action_payload or {}}
            for r in recs
        ],
        "news_briefing": [
            {"id": n.id, "headline": n.headline, "publisher": n.publisher, "source_url": n.source_url, "published_at": n.published_at.isoformat() if n.published_at else None}
            for n in news
        ],
    }
