from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.models.career_models import Competency, Roadmap
from app.models.core_models import Notification, StudentProfile
from app.models.ecosystem_models import AcademicSubject
from app.models.learning_models import (
    DailyPlan,
    DailyTask,
    Recommendation,
    SkillProficiency,
    SpacedRepetitionItem,
)


def _ensure_streak(db: Session, student_id: str) -> None:
    profile = db.query(StudentProfile).filter_by(user_id=student_id).first()
    if not profile:
        return
    # Recompute streak from recent days with at least 1 completed task
    recent_dates = {
        row[0]
        for row in db.query(DailyPlan.plan_date)
        .join(DailyTask, DailyTask.plan_id == DailyPlan.id)
        .filter(DailyPlan.student_id == student_id, DailyTask.status == "completed")
        .distinct()
        .all()
    }
    streak = 0
    cursor = date.today()
    if cursor not in recent_dates:
        cursor = cursor - timedelta(days=1)
    while cursor in recent_dates:
        streak += 1
        cursor -= timedelta(days=1)
    profile.current_streak_days = streak

    # Consistency score over last 7 planned days
    week_ago = date.today() - timedelta(days=7)
    tasks_7 = (
        db.query(DailyTask)
        .join(DailyPlan, DailyPlan.id == DailyTask.plan_id)
        .filter(DailyPlan.student_id == student_id, DailyPlan.plan_date >= week_ago)
        .all()
    )
    if tasks_7:
        done = sum(1 for t in tasks_7 if t.status == "completed")
        profile.consistency_score = int(round((done / len(tasks_7)) * 100))
    db.flush()


def generate_daily_plan(
    db: Session,
    student_id: str,
    target_date: date | None = None,
    force_regenerate: bool = False,
) -> DailyPlan:
    """Adaptively compose a daily plan from profile, academic exams, weaknesses, incomplete tasks, and active roadmap."""
    plan_date = target_date or date.today()
    existing = db.query(DailyPlan).filter_by(student_id=student_id, plan_date=plan_date).first()
    if existing and not force_regenerate:
        return existing

    if existing and force_regenerate:
        db.delete(existing)
        db.flush()

    profile = db.query(StudentProfile).filter_by(user_id=student_id).first()
    capacity = max(30, min(480, (profile.daily_study_minutes if profile else 120)))
    remaining = capacity
    notes: list[str] = []
    meta: dict = {"capacity_minutes": capacity, "adapted_from_incomplete": 0, "academic_exam_alerts": 0, "remediation_added": 0}
    planned_tasks: list[dict] = []
    used_competencies: set[str] = set()

    # 1. Urgent academic exams within next 10 days (academic/career balance!)
    subjects = db.query(AcademicSubject).filter_by(student_id=student_id).all()
    urgent_exams = [
        s for s in subjects if s.exam_date and 0 <= (s.exam_date - plan_date).days <= 10
    ]
    urgent_exams.sort(key=lambda s: s.exam_date)
    for subj in urgent_exams[:2]:
        days_left = (subj.exam_date - plan_date).days
        dur = min(45, max(25, remaining // 3))
        if remaining >= 20:
            planned_tasks.append({
                "subject": subj.name,
                "title": f"Exam Revision: {subj.name} ({days_left}d remaining)",
                "learning_objective": f"Consolidate high-yield topics and practice timed recall for {subj.name}.",
                "why_it_matters": f"Your academic exam is in {days_left} day(s). ZENO balances urgent college/school deadlines with long-term career work.",
                "estimated_minutes": dur,
                "difficulty": "intermediate",
                "source_type": "academic",
                "expected_outcome": "Complete active recall summary and solve 5 exam-style questions.",
                "assessment_criteria": "Verify weak chapters are logged for final revision.",
                "checklist": [
                    {"text": "Review core definitions & formulas", "done": False},
                    {"text": "Solve 5 timed practice questions", "done": False},
                    {"text": "Log any difficult sub-topic", "done": False},
                ],
                "resources": [],
            })
            remaining -= dur
            meta["academic_exam_alerts"] += 1
            notes.append(f"Prioritized {subj.name} exam prep ({days_left}d left).")

    # 2. Evidence-backed weak competencies (proficiency < 60 from real assessments)
    weak_profs = (
        db.query(SkillProficiency)
        .filter(
            SkillProficiency.student_id == student_id,
            SkillProficiency.evidence_count > 0,
            SkillProficiency.proficiency_score < 60,
        )
        .order_by(SkillProficiency.proficiency_score.asc())
        .all()
    )
    comp_map = {c.code: c for c in db.query(Competency).all()}
    for wp in weak_profs[:2]:
        if remaining < 20:
            break
        comp = comp_map.get(wp.competency_code)
        weak_label = ", ".join((wp.weaknesses or [])[:2]) or "core fundamentals"
        dur = min(35, remaining)
        planned_tasks.append({
            "competency_code": wp.competency_code,
            "subject": wp.competency_name or wp.competency_code,
            "title": f"Targeted Remediation: {wp.competency_name or wp.competency_code}",
            "learning_objective": f"Close demonstrated gaps in {weak_label} (current assessed proficiency: {int(wp.proficiency_score)}%).",
            "why_it_matters": "Recent assessment evidence flagged this weakness. Fixing it now prevents compounding errors in advanced stages.",
            "estimated_minutes": dur,
            "difficulty": "beginner",
            "source_type": "assessment_remediation",
            "adaptation_action": "prerequisite_review",
            "expected_outcome": "Explain the concept in your own words and pass a follow-up check.",
            "assessment_criteria": "Score ≥ 70% on next diagnostic attempt.",
            "checklist": [
                {"text": f"Revisit fundamentals of {weak_label}", "done": False},
                {"text": "Complete 3 scaffolded practice problems", "done": False},
                {"text": "Retake short assessment check", "done": False},
            ],
            "resources": comp.resources if comp else [],
        })
        used_competencies.add(wp.competency_code)
        remaining -= dur
        meta["remediation_added"] += 1
        notes.append(f"Added remediation for {wp.competency_name} ({int(wp.proficiency_score)}%).")

    # 3. Intelligent rollover from incomplete tasks in prior 3 days (NO blind duplication!)
    prev_plans = (
        db.query(DailyPlan)
        .filter(DailyPlan.student_id == student_id, DailyPlan.plan_date < plan_date, DailyPlan.plan_date >= plan_date - timedelta(days=3))
        .order_by(DailyPlan.plan_date.desc())
        .all()
    )
    incomplete_prev: list[DailyTask] = []
    for pp in prev_plans:
        for t in pp.tasks:
            if t.status in ("not_started", "in_progress", "partially_completed", "difficult"):
                incomplete_prev.append(t)

    # Cap rollover slots so student is never buried by backlog
    rollover_limit = 2
    rollover_added = 0
    for old in incomplete_prev:
        if rollover_added >= rollover_limit or remaining < 15:
            break
        if old.competency_code and old.competency_code in used_competencies:
            continue
        if old.status == "difficult":
            action = "reduced_difficulty"
            new_dur = max(15, min(25, old.estimated_minutes // 2 + 5))
            new_diff = "beginner"
            new_title = f"Step-by-step Review: {old.title}"
            rationale = "Yesterday you marked this difficult, so ZENO scaled it down to a focused foundational block."
        elif old.status == "partially_completed":
            action = "split_smaller"
            new_dur = max(15, min(25, old.estimated_minutes - min(old.actual_minutes, old.estimated_minutes // 2)))
            new_diff = old.difficulty
            new_title = f"Finish Remaining Part: {old.title}"
            rationale = "You already started this task. Only the remaining focused portion is scheduled today."
        else:
            action = "carried_forward"
            # Shrink slightly if workload is heavy to avoid repeating yesterday's overload
            new_dur = max(15, min(30, int(old.estimated_minutes * 0.75)))
            new_diff = old.difficulty
            new_title = f"Rescheduled Focus: {old.title}"
            rationale = f"Prioritized without blindly duplicating your full backlog (adapted to {new_dur} min)."

        planned_tasks.append({
            "competency_code": old.competency_code,
            "subject": old.subject,
            "title": new_title,
            "learning_objective": old.learning_objective,
            "why_it_matters": rationale,
            "estimated_minutes": new_dur,
            "difficulty": new_diff,
            "source_type": old.source_type,
            "adaptation_action": action,
            "expected_outcome": old.expected_outcome or "Complete the focused slice and record outcome.",
            "assessment_criteria": old.assessment_criteria or "Mark status honestly (or Difficult if stuck).",
            "checklist": [{"text": "Complete focused slice", "done": False}, {"text": "Summarize one takeaway", "done": False}],
            "resources": old.resources or [],
        })
        if old.competency_code:
            used_competencies.add(old.competency_code)
        remaining -= new_dur
        rollover_added += 1
        meta["adapted_from_incomplete"] += 1

    if incomplete_prev:
        deferred = max(0, len(incomplete_prev) - rollover_added)
        notes.append(
            f"Adapted {rollover_added} incomplete task(s) from recent days"
            + (f"; deferred {deferred} lower-priority item(s) to prevent overload." if deferred else ".")
        )

    # 4. Due spaced repetition retrieval reviews
    due_sr = (
        db.query(SpacedRepetitionItem)
        .filter(
            SpacedRepetitionItem.student_id == student_id,
            SpacedRepetitionItem.next_review_date <= plan_date,
        )
        .all()
    )
    for item in due_sr[:1]:
        if remaining < 15 or item.competency_code in used_competencies:
            continue
        comp = comp_map.get(item.competency_code)
        planned_tasks.append({
            "competency_code": item.competency_code,
            "subject": comp.name if comp else item.competency_code,
            "title": f"Spaced Retrieval: {comp.name if comp else item.competency_code}",
            "learning_objective": "Active recall review scheduled by forgetting-curve spacing.",
            "why_it_matters": "Retrieving concepts from memory strengthens long-term retention far more than rereading.",
            "estimated_minutes": 15,
            "difficulty": "beginner",
            "source_type": "revision",
            "expected_outcome": "Recall 3 key principles without notes, then verify gaps.",
            "assessment_criteria": "Update recall confidence after review.",
            "checklist": [{"text": "Write key ideas from memory", "done": False}, {"text": "Check notes for missed points", "done": False}],
            "resources": comp.resources if comp else [],
        })
        used_competencies.add(item.competency_code)
        remaining -= 15

    # 5. Next prerequisite-ready milestones from active roadmap
    active_rm = db.query(Roadmap).filter_by(student_id=student_id, status="active").first()
    if active_rm:
        pending_ms = [m for m in active_rm.milestones if m.status != "completed"]
        completed_codes = {m.competency_code for m in active_rm.milestones if m.status == "completed" and m.competency_code}
        for ms in pending_ms:
            if remaining < 20:
                break
            if ms.competency_code and ms.competency_code in used_competencies:
                continue
            # Prefer prerequisite-satisfied milestones first
            prereqs_met = all(p in completed_codes for p in (ms.prerequisites or []))
            if not prereqs_met and len(pending_ms) > 2:
                continue
            dur = min(35, max(20, remaining if remaining <= 35 else 30))
            planned_tasks.append({
                "competency_code": ms.competency_code,
                "subject": ms.stage_title or active_rm.title,
                "title": f"Core Focus: {ms.title}",
                "learning_objective": ms.description or f"Advance {ms.title} toward your active goal.",
                "why_it_matters": f"Required milestone in Stage {ms.stage_order} of {active_rm.title}.",
                "estimated_minutes": dur,
                "difficulty": "beginner" if ms.stage_order == 1 else "intermediate",
                "source_type": "career",
                "expected_outcome": "Produce concise notes or solve 3–5 applied exercises.",
                "assessment_criteria": "Demonstrate competency via practice or diagnostic check — watching tutorials alone is not mastery.",
                "checklist": [
                    {"text": f"Study core concepts of {ms.title}", "done": False},
                    {"text": "Complete hands-on practice exercises", "done": False},
                    {"text": "Note one question to ask ZENO Mentor", "done": False},
                ],
                "resources": ms.resources or [],
            })
            if ms.competency_code:
                used_competencies.add(ms.competency_code)
            remaining -= dur
    else:
        domain_code = (profile.domain_code if profile else "") or ""
        domain_comp = None
        if domain_code:
            domain_comp = (
                db.query(Competency)
                .filter(Competency.domain_code == domain_code)
                .order_by(Competency.difficulty.asc(), Competency.estimated_hours.asc())
                .first()
            )
        if domain_comp and remaining >= 20:
            dur = min(30, remaining)
            planned_tasks.append({
                "competency_code": domain_comp.code,
                "subject": domain_comp.domain_code.replace("_", " ").title(),
                "title": f"Domain Foundation: {domain_comp.name}",
                "learning_objective": domain_comp.description or f"Build baseline clarity in {domain_comp.name}.",
                "why_it_matters": "Aligned strictly to your chosen education domain until you activate a full career roadmap.",
                "estimated_minutes": dur,
                "difficulty": "beginner",
                "source_type": "career",
                "expected_outcome": "Write down 3 key takeaways and pick your target pathway in Career Roadmap.",
                "assessment_criteria": "Complete the matching domain diagnostic when ready.",
                "checklist": [
                    {"text": f"Explore core ideas of {domain_comp.name}", "done": False},
                    {"text": "Activate your target pathway in Career Roadmap", "done": False},
                ],
                "resources": domain_comp.resources or [],
            })
            remaining -= dur
        notes.append("No active career roadmap selected yet — choose a career pathway matching your domain to unlock prerequisite-sequenced daily tasks.")

    # 6. Balanced communication / career hygiene slot if capacity remains
    if remaining >= 15:
        comm_dur = min(15, remaining)
        planned_tasks.append({
            "competency_code": "comm_english",
            "subject": "Communication & Growth",
            "title": "10-Minute Articulation & Reflection",
            "learning_objective": "Explain today's primary concept aloud clearly in under 3 minutes.",
            "why_it_matters": "Interviews, vivas, SSB, and research presentations reward concise, structured explanation.",
            "estimated_minutes": comm_dur,
            "difficulty": "beginner",
            "source_type": "communication",
            "expected_outcome": "Short spoken or written summary capturing one insight and one open gap.",
            "assessment_criteria": "Clear structure: concept → example → why it matters.",
            "checklist": [{"text": "Explain key concept aloud or in notes", "done": False}],
            "resources": [],
        })
        remaining -= comm_dur

    total_planned = sum(t["estimated_minutes"] for t in planned_tasks)
    plan = DailyPlan(
        student_id=student_id,
        plan_date=plan_date,
        total_planned_minutes=total_planned,
        adaptation_notes=" ".join(notes) if notes else f"Balanced plan generated for your {capacity}-minute study capacity.",
        generation_metadata=meta,
    )
    db.add(plan)
    db.flush()

    for idx, tdata in enumerate(planned_tasks, start=1):
        db.add(DailyTask(plan_id=plan.id, student_id=student_id, priority_order=idx, **tdata))

    if plan_date == date.today():
        db.add(
            Notification(
                user_id=student_id,
                category="plan",
                title="Today's adaptive plan is ready",
                body=f"{len(planned_tasks)} focused tasks planned ({total_planned} min total).",
                link_url="/today",
            )
        )

    db.commit()
    db.refresh(plan)
    return plan


def update_task_status(
    db: Session,
    student_id: str,
    task_id: str,
    *,
    status: str,
    actual_minutes: int | None = None,
    incompletion_reason: str = "",
    checklist: list | None = None,
) -> DailyTask | None:
    task = db.query(DailyTask).filter_by(id=task_id, student_id=student_id).first()
    if not task:
        return None
    task.status = status
    if actual_minutes is not None:
        task.actual_minutes = max(0, actual_minutes)
    if incompletion_reason:
        task.incompletion_reason = incompletion_reason
    if checklist is not None:
        task.checklist = checklist

    # Schedule spaced repetition when a competency task is completed
    if status == "completed" and task.competency_code:
        sr = db.query(SpacedRepetitionItem).filter_by(
            student_id=student_id, competency_code=task.competency_code
        ).first()
        if not sr:
            db.add(
                SpacedRepetitionItem(
                    student_id=student_id,
                    competency_code=task.competency_code,
                    interval_days=2,
                    next_review_date=date.today() + timedelta(days=2),
                    repetitions=1,
                )
            )
        else:
            sr.repetitions += 1
            sr.interval_days = min(30, int(round(sr.interval_days * sr.ease_factor)))
            sr.next_review_date = date.today() + timedelta(days=sr.interval_days)

    # Surface an explainable recommendation if student marks task difficult
    if status == "difficult":
        db.add(
            Recommendation(
                student_id=student_id,
                category="weakness",
                observation=f"You marked '{task.title}' as difficult.",
                why_it_matters="Struggling on a core objective often signals a missing prerequisite or too large a learning jump.",
                suggested_action=f"Ask the ZENO AI Mentor to break down '{task.subject}' with examples, and tomorrow's plan will scale it down automatically.",
                action_payload={"route": "/mentor", "competency_code": task.competency_code},
            )
        )

    _ensure_streak(db, student_id)
    db.commit()
    db.refresh(task)
    return task
