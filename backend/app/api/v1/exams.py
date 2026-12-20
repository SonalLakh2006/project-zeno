"""Professional CBT Examination System API.

Serves TWO strictly isolated workflows:
1. Student Self-Assessment Centre (Quick 10, Practice 20, Standard 50, Advanced 75, Comprehensive 100)
   with AI generation, verified question bank fallback, and learning-progress recommendations.
2. Teacher / Institution Examinations (question bank, AI draft review, scheduling, security policy,
   descriptive answer evaluation, result publishing, and CSV reporting).

Timer is strictly server-authoritative (expires_at = started_at + duration).
Browser refresh, logout/login, or devtools cannot reset the timer.
"""
from __future__ import annotations

import csv
import io
import json
import random
import re
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.audit import log_audit
from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import get_current_user, require_role
from app.core.security import rate_limiter
from app.models.career_models import Roadmap
from app.models.core_models import Notification, StudentProfile, User
from app.models.ecosystem_models import (
    AcademicRecord,
    CbtSelfAttempt,
    CbtSelfExam,
    CbtTopicPerformance,
    CbtViolationLog,
    Classroom,
    ClassroomEnrollment,
    ExamAttempt,
    ExamIntegrityEvent,
    Examination,
    QuestionBankItem,
)
from app.models.learning_models import DailyTask
from app.services.cbt_engine import (
    MODE_PRESETS,
    VALID_Q_TYPES,
    evaluate_cbt_questions,
    generate_ai_performance_analysis,
    generate_cbt_questions,
    record_topic_performance_and_plan_feedback,
)
from app.services.llm_gateway import LLMUnavailableError, generate_completion

router = APIRouter(prefix="/exams", tags=["exams"])


class QuestionIn(BaseModel):
    domain_code: str = "general"
    subject: str = Field(min_length=1, max_length=120)
    topic: str = ""
    learning_outcome: str = ""
    difficulty: str = "medium"
    question_type: str = "mcq"
    prompt: str = Field(min_length=5)
    options: list[str] = []
    correct_answer: object = 0
    explanation: str = ""
    marks: float = Field(default=1.0, gt=0, le=100)


class QuestionGenerateIn(BaseModel):
    subject: str = Field(min_length=2, max_length=120)
    topic: str = Field(min_length=2, max_length=150)
    difficulty: str = "medium"
    question_count: int = Field(default=5, ge=1, le=100)
    learning_outcome: str = ""
    exam_format: str = "mcq"


class QuestionImportIn(BaseModel):
    questions: list[QuestionIn]


class CreateTimedExamIn(BaseModel):
    classroom_id: str
    title: str = Field(min_length=3, max_length=200)
    subject: str = Field(min_length=1, max_length=120)
    topic: str = ""
    domain_code: str = "general"
    difficulty_level: str = "mixed"
    instructions: str = ""
    duration_minutes: int = Field(gt=0, le=360)
    total_marks: float = Field(default=100.0, gt=0)
    passing_marks: float = Field(default=40.0, ge=0)
    negative_marking: float = Field(default=0.0, ge=0, le=10)
    scheduled_at: datetime | None = None
    available_from: datetime | None = None
    available_until: datetime | None = None
    randomize: bool = True
    fullscreen: bool = True
    tab_visibility: bool = True
    max_violations: int = Field(default=3, ge=1, le=20)
    auto_submit_on_limit: bool = False
    camera_optional: bool = True
    require_camera: bool = False
    block_copy_paste: bool = True
    results_published: bool = True
    show_explanations: bool = True
    question_ids: list[str] = []
    inline_questions: list[dict] = []


class SelfExamGenerateIn(BaseModel):
    subject: str = Field(min_length=2, max_length=120)
    topics: list[str] = []
    domain_code: str = ""
    difficulty: str = "moderate_to_difficult"  # easy|medium|moderate_to_difficult|hard|mixed
    exam_format: str = "mixed"  # mixed|mcq|multi_select|true_false|numerical|short_answer|coding|case_study
    mode_label: str = "standard"  # quick|practice|standard|advanced|comprehensive|custom
    question_count: int = Field(default=50, ge=5, le=100)
    duration_minutes: int | None = Field(default=None, ge=5, le=300)
    negative_marking: float = Field(default=0.0, ge=0, le=5)
    security_mode: str = "practice"  # practice|strict
    use_ai: bool = True
    camera_optional: bool = False


class StartAttemptIn(BaseModel):
    acknowledged_integrity: bool = True
    camera_consented: bool = False


class SaveAnswersIn(BaseModel):
    answers: dict[str, object]


class SaveCbtStateIn(BaseModel):
    answers: dict[str, object] | None = None
    visited_ids: list[str] | None = None
    marked_for_review_ids: list[str] | None = None
    question_times: dict[str, int] | None = None
    current_question_index: int | None = None
    camera_consented: bool | None = None


class IntegrityReportIn(BaseModel):
    event_type: str
    severity: str = "warning"
    details: str = ""


class ManualEvalIn(BaseModel):
    manual_scores: dict[str, float]
    teacher_feedback: str = ""


def _utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _strip_answer(q: dict) -> dict:
    return {
        "id": q["id"],
        "question_type": q.get("question_type", "mcq"),
        "subject": q.get("subject", ""),
        "topic": q.get("topic", ""),
        "difficulty": q.get("difficulty", "medium"),
        "marks": q.get("marks", 1.0),
        "prompt": q["prompt"],
        "image_url": q.get("image_url", ""),
        "options": q.get("options", []),
    }


def _auto_duration(q_count: int, exam_format: str) -> int:
    if exam_format in {"short_answer", "long_answer", "coding", "case_study"}:
        return max(15, min(240, int(q_count * 2.5)))
    if q_count <= 10:
        return 15
    if q_count <= 20:
        return 30
    if q_count <= 50:
        return 60
    if q_count <= 75:
        return 90
    return 120


def _log_violation(
    db: Session,
    *,
    kind: str,
    exam_id: str,
    attempt_id: str,
    student_id: str,
    event_type: str,
    severity: str = "warning",
    details: str = "",
) -> None:
    db.add(
        CbtViolationLog(
            attempt_kind=kind,
            exam_id=exam_id,
            attempt_id=attempt_id,
            student_id=student_id,
            event_type=event_type,
            severity=severity,
            details=details[:500],
        )
    )
    if kind == "teacher":
        db.add(
            ExamIntegrityEvent(
                exam_id=exam_id,
                attempt_id=attempt_id,
                student_id=student_id,
                event_type=event_type,
                severity=severity,
                details=details[:500],
            )
        )


def _apply_state_patch(attempt, payload: SaveCbtStateIn) -> None:
    if payload.answers is not None:
        merged = dict(attempt.answers or {})
        for k, v in payload.answers.items():
            if v is None or v == "" or v == []:
                merged.pop(k, None)
            else:
                merged[k] = v
        attempt.answers = merged
    if payload.visited_ids is not None:
        attempt.visited_ids = sorted(set(attempt.visited_ids or []) | set(payload.visited_ids))
    if payload.marked_for_review_ids is not None:
        attempt.marked_for_review_ids = list(dict.fromkeys(payload.marked_for_review_ids))
    if payload.question_times is not None:
        qt = dict(attempt.question_times or {})
        for k, v in payload.question_times.items():
            qt[k] = max(int(qt.get(k, 0) or 0), int(v or 0))
        attempt.question_times = qt
    if payload.current_question_index is not None:
        attempt.current_question_index = max(0, int(payload.current_question_index))
    if payload.camera_consented is not None:
        attempt.camera_consented = bool(payload.camera_consented)


def _serialize_session_payload(
    *,
    attempt,
    exam_id: str,
    title: str,
    subject: str,
    instructions: str,
    duration_minutes: int,
    total_marks: float,
    negative_marking: float,
    questions: list[dict],
    integrity_config: dict,
    proctoring_config: dict,
    candidate_name: str,
    candidate_zeno_id: str,
    kind: str,
    question_source: str = "teacher",
    source_note: str = "",
) -> dict:
    now = datetime.now(timezone.utc)
    started = _utc(attempt.started_at) or now
    exp = _utc(attempt.expires_at) or now
    rem_sec = max(0, int((exp - now).total_seconds()))
    q_map = {q["id"]: q for q in questions}
    ordered = [_strip_answer(q_map[qid]) for qid in (attempt.question_order or []) if qid in q_map]
    if not ordered:
        ordered = [_strip_answer(q) for q in questions]
    return {
        "kind": kind,
        "attempt_id": attempt.id,
        "exam_id": exam_id,
        "title": title,
        "subject": subject,
        "instructions": instructions,
        "candidate_name": candidate_name,
        "candidate_zeno_id": candidate_zeno_id,
        "duration_minutes": duration_minutes,
        "total_marks": total_marks,
        "negative_marking": negative_marking,
        "question_source": question_source,
        "source_note": source_note,
        "status": attempt.status,
        "started_at": started.isoformat(),
        "expires_at": exp.isoformat(),
        "server_time": now.isoformat(),
        "remaining_seconds": rem_sec,
        "refresh_count": attempt.refresh_count or 0,
        "violation_count": attempt.violation_count or 0,
        "current_question_index": attempt.current_question_index or 0,
        "visited_ids": attempt.visited_ids or [],
        "marked_for_review_ids": attempt.marked_for_review_ids or [],
        "question_times": attempt.question_times or {},
        "answers": attempt.answers or {},
        "camera_consented": bool(attempt.camera_consented),
        "integrity_config": integrity_config or {},
        "proctoring_config": proctoring_config or {},
        "questions": ordered,
        "integrity_notice": "Browser fullscreen, tab-switch, copy/paste, and optional camera monitoring record telemetry only. They cannot guarantee prevention of external devices.",
    }


def _finalize_teacher_attempt(db: Session, exam: Examination, attempt: ExamAttempt, forced_status: str) -> dict:
    analytics = evaluate_cbt_questions(
        exam.questions or [],
        attempt.answers or {},
        attempt.question_times or {},
        subject=exam.subject,
        started_at=_utc(attempt.started_at) or datetime.now(timezone.utc),
        negative_marking=float(exam.negative_marking or 0.0),
        passing_marks=float(exam.passing_marks or 0.0),
        manual_scores=attempt.manual_scores or {},
    )
    now = datetime.now(timezone.utc)
    attempt.status = forced_status
    attempt.submitted_at = now
    attempt.score = analytics["score"]
    attempt.percentage = analytics["percentage"]
    attempt.correct_count = analytics["correct_count"]
    attempt.incorrect_count = analytics["incorrect_count"]
    attempt.unanswered_count = analytics["unanswered_count"]
    attempt.analytics = analytics
    _log_violation(
        db,
        kind="teacher",
        exam_id=exam.id,
        attempt_id=attempt.id,
        student_id=attempt.student_id,
        event_type="auto_submitted" if forced_status == "auto_submitted" else "submitted",
        severity="info",
        details=f"Score: {attempt.score}/{analytics['max_possible_marks']}",
    )
    record_topic_performance_and_plan_feedback(
        db,
        student_id=attempt.student_id,
        domain_code=exam.domain_code or "general",
        subject=exam.subject,
        analytics=analytics,
        exam_title=exam.title,
    )
    # Persist verified AcademicRecord only once (update if re-evaluated)
    rec = (
        db.query(AcademicRecord)
        .filter_by(student_id=attempt.student_id, title=exam.title, record_type="exam_mark")
        .first()
    )
    if rec:
        rec.score = attempt.score
        rec.max_score = analytics["max_possible_marks"]
    else:
        db.add(
            AcademicRecord(
                student_id=attempt.student_id,
                subject_name=exam.subject,
                record_type="exam_mark",
                title=exam.title,
                score=attempt.score,
                max_score=analytics["max_possible_marks"],
                provenance="teacher_submitted",
                verification_status="verified",
                submitted_by_id=exam.created_by_id,
                notes=f"CBT exam ({forced_status}) · Violations: {attempt.violation_count}",
            )
        )
    return analytics


def _finalize_self_attempt(db: Session, exam: CbtSelfExam, attempt: CbtSelfAttempt, forced_status: str) -> dict:
    analytics = evaluate_cbt_questions(
        exam.questions or [],
        attempt.answers or {},
        attempt.question_times or {},
        subject=exam.subject,
        started_at=_utc(attempt.started_at) or datetime.now(timezone.utc),
        negative_marking=float(exam.negative_marking or 0.0),
        passing_marks=float(exam.total_marks or 0.0) * 0.4,
    )
    now = datetime.now(timezone.utc)
    attempt.status = forced_status
    attempt.submitted_at = now
    attempt.score = analytics["score"]
    attempt.percentage = analytics["percentage"]
    attempt.correct_count = analytics["correct_count"]
    attempt.incorrect_count = analytics["incorrect_count"]
    attempt.unanswered_count = analytics["unanswered_count"]
    attempt.analytics = analytics
    _log_violation(
        db,
        kind="self",
        exam_id=exam.id,
        attempt_id=attempt.id,
        student_id=attempt.student_id,
        event_type="auto_submitted" if forced_status == "auto_submitted" else "submitted",
        severity="info",
        details=f"Self-assessment score: {attempt.score}/{analytics['max_possible_marks']}",
    )
    record_topic_performance_and_plan_feedback(
        db,
        student_id=attempt.student_id,
        domain_code=exam.domain_code or "general",
        subject=exam.subject,
        analytics=analytics,
        exam_title=exam.title,
    )
    return analytics


# =====================================================================
# MODE PRESETS & STUDENT SELF-ASSESSMENT CENTRE
# =====================================================================
@router.get("/modes")
def get_exam_modes():
    return {"modes": MODE_PRESETS, "question_types": sorted(VALID_Q_TYPES)}


@router.get("/self/recommendations")
def recommended_self_assessments(
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    profile = db.query(StudentProfile).filter_by(user_id=user.id).first()
    domain_code = (profile.domain_code if profile else "") or "school"

    completed_tasks = (
        db.query(DailyTask)
        .filter_by(student_id=user.id, status="completed")
        .order_by(DailyTask.updated_at.desc())
        .limit(20)
        .all()
    )
    studied_topics: dict[str, list[str]] = {}
    for t in completed_tasks:
        subj = (t.subject or "General").strip()
        studied_topics.setdefault(subj, [])
        clean = t.title.replace("Core Focus:", "").replace("Domain Foundation:", "").strip()
        if clean and clean not in studied_topics[subj]:
            studied_topics[subj].append(clean)

    weak_rows = (
        db.query(CbtTopicPerformance)
        .filter(CbtTopicPerformance.student_id == user.id, CbtTopicPerformance.accuracy_percent < 65)
        .order_by(CbtTopicPerformance.accuracy_percent.asc())
        .limit(5)
        .all()
    )
    mastered_rows = (
        db.query(CbtTopicPerformance)
        .filter(CbtTopicPerformance.student_id == user.id, CbtTopicPerformance.accuracy_percent >= 80)
        .all()
    )
    mastered_topics = [f"{r.subject}: {r.topic} ({int(r.accuracy_percent)}%)" for r in mastered_rows]

    recs = []
    for w in weak_rows:
        recs.append({
            "kind": "weak_topic_retest",
            "subject": w.subject,
            "topics": [w.topic],
            "question_count": 10,
            "mode_label": "quick",
            "difficulty": "medium",
            "reason": f"Scored {int(w.accuracy_percent)}% previously — targeted Quick Test recommended.",
        })
    for subj, topics in list(studied_topics.items())[:3]:
        recs.append({
            "kind": "progress_based",
            "subject": subj,
            "topics": topics[:4],
            "question_count": 20,
            "mode_label": "practice",
            "difficulty": "moderate_to_difficult",
            "reason": f"Based on your completed study tasks in {subj}.",
        })
    if not recs and profile and profile.subjects:
        recs.append({
            "kind": "profile_subject",
            "subject": str(profile.subjects[0]),
            "topics": [str(s) for s in profile.subjects[:3]],
            "question_count": 50,
            "mode_label": "standard",
            "difficulty": "moderate_to_difficult",
            "reason": f"Standard 50-question diagnostic tailored to your {domain_code.replace('_', ' ')} profile.",
        })

    return {
        "domain_code": domain_code,
        "recommended": recs,
        "mastered_topics": mastered_topics,
        "weak_topics": [
            {"subject": w.subject, "topic": w.topic, "accuracy_percent": w.accuracy_percent}
            for w in weak_rows
        ],
    }


@router.post("/self/generate", status_code=status.HTTP_201_CREATED)
async def generate_self_exam(
    payload: SelfExamGenerateIn,
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    if payload.use_ai:
        rate_limiter.check(f"ai:{user.id}", get_settings().rate_limit_ai_per_min)
    profile = db.query(StudentProfile).filter_by(user_id=user.id).first()
    domain_code = payload.domain_code.strip() or (profile.domain_code if profile else "general")
    clean_topics = [t.strip() for t in payload.topics if t.strip()]
    duration = payload.duration_minutes or _auto_duration(payload.question_count, payload.exam_format)

    gen = await generate_cbt_questions(
        db,
        user_id=user.id,
        subject=payload.subject.strip(),
        topics=clean_topics,
        domain_code=domain_code,
        difficulty=payload.difficulty,
        exam_format=payload.exam_format,
        question_count=payload.question_count,
        use_ai=payload.use_ai,
    )
    if not gen["questions"]:
        raise HTTPException(
            status_code=503,
            detail=f"Unable to generate questions: {gen['source_note']}",
        )

    total_marks = round(sum(float(q.get("marks", 1.0)) for q in gen["questions"]), 2)
    is_strict = payload.security_mode == "strict"
    exam = CbtSelfExam(
        student_id=user.id,
        title=f"{payload.subject.strip()} — {len(gen['questions'])}-Question CBT ({payload.mode_label.title()})",
        domain_code=domain_code,
        subject=payload.subject.strip(),
        topics=clean_topics,
        difficulty=payload.difficulty,
        exam_format=payload.exam_format,
        mode_label=payload.mode_label,
        duration_minutes=duration,
        total_marks=total_marks,
        negative_marking=payload.negative_marking,
        instructions=(
            "Read each question carefully. Use Save & Next to record your response and navigate forward, "
            "or Mark for Review to revisit flagged questions. Timer runs continuously on the server and "
            "auto-submits at 00:00:00."
        ),
        question_source=gen["question_source"],
        ai_provider=gen["ai_provider"],
        ai_model=gen["ai_model"],
        source_note=gen["source_note"],
        security_mode=payload.security_mode,
        integrity_config={
            "fullscreen": is_strict,
            "tab_visibility": is_strict,
            "randomize": True,
            "max_violations": 3 if is_strict else 10,
            "auto_submit_on_limit": is_strict,
        },
        proctoring_config={
            "camera_optional": payload.camera_optional,
            "require_camera": False,
            "block_copy_paste": is_strict,
            "strict_mode": is_strict,
        },
        questions=gen["questions"],
    )
    db.add(exam)
    db.commit()
    db.refresh(exam)
    return {
        "id": exam.id,
        "title": exam.title,
        "subject": exam.subject,
        "topics": exam.topics,
        "domain_code": exam.domain_code,
        "question_count": len(exam.questions),
        "requested_count": payload.question_count,
        "duration_minutes": exam.duration_minutes,
        "total_marks": exam.total_marks,
        "negative_marking": exam.negative_marking,
        "question_source": exam.question_source,
        "ai_provider": exam.ai_provider,
        "ai_model": exam.ai_model,
        "source_note": exam.source_note,
        "security_mode": exam.security_mode,
        "integrity_config": exam.integrity_config,
        "proctoring_config": exam.proctoring_config,
        "instructions": exam.instructions,
    }


@router.get("/self")
def list_self_exams(
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    rows = db.query(CbtSelfExam).filter_by(student_id=user.id).order_by(CbtSelfExam.created_at.desc()).limit(40).all()
    out = []
    for e in rows:
        att = (
            db.query(CbtSelfAttempt)
            .filter_by(self_exam_id=e.id, student_id=user.id)
            .order_by(CbtSelfAttempt.created_at.desc())
            .first()
        )
        out.append({
            "id": e.id,
            "title": e.title,
            "subject": e.subject,
            "topics": e.topics or [],
            "difficulty": e.difficulty,
            "question_count": len(e.questions or []),
            "duration_minutes": e.duration_minutes,
            "total_marks": e.total_marks,
            "question_source": e.question_source,
            "source_note": e.source_note,
            "security_mode": e.security_mode,
            "latest_attempt_id": att.id if att else None,
            "latest_status": att.status if att else None,
            "latest_percentage": att.percentage if att and att.status != "in_progress" else None,
            "created_at": e.created_at.isoformat(),
        })
    return out


@router.get("/self/{exam_id}")
def get_self_exam_preview(
    exam_id: str,
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    e = db.query(CbtSelfExam).filter_by(id=exam_id, student_id=user.id).first()
    if not e:
        raise HTTPException(status_code=404, detail="Self-assessment exam not found.")
    return {
        "kind": "self",
        "id": e.id,
        "title": e.title,
        "subject": e.subject,
        "topics": e.topics or [],
        "difficulty": e.difficulty,
        "exam_format": e.exam_format,
        "question_count": len(e.questions or []),
        "duration_minutes": e.duration_minutes,
        "total_marks": e.total_marks,
        "negative_marking": e.negative_marking,
        "instructions": e.instructions,
        "question_source": e.question_source,
        "source_note": e.source_note,
        "security_mode": e.security_mode,
        "integrity_config": e.integrity_config or {},
        "proctoring_config": e.proctoring_config or {},
    }


@router.post("/self/{exam_id}/start")
def start_self_exam(
    exam_id: str,
    payload: StartAttemptIn,
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    ex = db.query(CbtSelfExam).filter_by(id=exam_id, student_id=user.id).first()
    if not ex:
        raise HTTPException(status_code=404, detail="Self-assessment exam not found.")
    if not payload.acknowledged_integrity:
        raise HTTPException(status_code=400, detail="Please acknowledge the examination instructions before starting.")

    now = datetime.now(timezone.utc)
    existing = (
        db.query(CbtSelfAttempt)
        .filter_by(self_exam_id=ex.id, student_id=user.id, status="in_progress")
        .first()
    )
    if existing:
        exp = _utc(existing.expires_at)
        if exp and now >= exp:
            analytics = _finalize_self_attempt(db, ex, existing, forced_status="auto_submitted")
            db.commit()
            return {"attempt_id": existing.id, "status": existing.status, "score": existing.score, "percentage": existing.percentage, "analytics": analytics}
        existing.refresh_count = (existing.refresh_count or 0) + 1
        _log_violation(db, kind="self", exam_id=ex.id, attempt_id=existing.id, student_id=user.id, event_type="reconnected", severity="info", details=f"Session resumed (count={existing.refresh_count})")
        db.commit()
        return _serialize_session_payload(
            attempt=existing,
            exam_id=ex.id,
            title=ex.title,
            subject=ex.subject,
            instructions=ex.instructions,
            duration_minutes=ex.duration_minutes,
            total_marks=ex.total_marks,
            negative_marking=ex.negative_marking,
            questions=ex.questions or [],
            integrity_config=ex.integrity_config or {},
            proctoring_config=ex.proctoring_config or {},
            candidate_name=user.full_name,
            candidate_zeno_id=user.zeno_id or "",
            kind="self",
            question_source=ex.question_source,
            source_note=ex.source_note,
        )

    q_ids = [q["id"] for q in (ex.questions or [])]
    if (ex.integrity_config or {}).get("randomize", True):
        random.shuffle(q_ids)
    expires_at = now + timedelta(minutes=max(1, ex.duration_minutes))
    attempt = CbtSelfAttempt(
        self_exam_id=ex.id,
        student_id=user.id,
        started_at=now,
        expires_at=expires_at,
        acknowledged_integrity=True,
        camera_consented=payload.camera_consented,
        question_order=q_ids,
        visited_ids=[q_ids[0]] if q_ids else [],
        answers={},
        status="in_progress",
    )
    db.add(attempt)
    db.flush()
    _log_violation(db, kind="self", exam_id=ex.id, attempt_id=attempt.id, student_id=user.id, event_type="started", severity="info", details="Self-assessment started")
    db.commit()
    db.refresh(attempt)
    return _serialize_session_payload(
        attempt=attempt,
        exam_id=ex.id,
        title=ex.title,
        subject=ex.subject,
        instructions=ex.instructions,
        duration_minutes=ex.duration_minutes,
        total_marks=ex.total_marks,
        negative_marking=ex.negative_marking,
        questions=ex.questions or [],
        integrity_config=ex.integrity_config or {},
        proctoring_config=ex.proctoring_config or {},
        candidate_name=user.full_name,
        candidate_zeno_id=user.zeno_id or "",
        kind="self",
        question_source=ex.question_source,
        source_note=ex.source_note,
    )


@router.patch("/self/attempts/{attempt_id}/state")
def autosave_self_state(
    attempt_id: str,
    payload: SaveCbtStateIn,
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    attempt = db.query(CbtSelfAttempt).filter_by(id=attempt_id, student_id=user.id).first()
    if not attempt:
        raise HTTPException(status_code=404, detail="Attempt not found.")
    ex = db.get(CbtSelfExam, attempt.self_exam_id)
    if attempt.status != "in_progress":
        return {"status": attempt.status, "remaining_seconds": 0, "score": attempt.score, "percentage": attempt.percentage}

    now = datetime.now(timezone.utc)
    exp = _utc(attempt.expires_at)
    if exp and now >= exp:
        analytics = _finalize_self_attempt(db, ex, attempt, forced_status="auto_submitted")
        db.commit()
        return {"status": "auto_submitted", "remaining_seconds": 0, "score": attempt.score, "percentage": attempt.percentage, "analytics": analytics}

    _apply_state_patch(attempt, payload)
    db.commit()
    return {
        "status": "in_progress",
        "saved_count": len(attempt.answers or {}),
        "server_time": now.isoformat(),
        "remaining_seconds": max(0, int((exp - now).total_seconds())) if exp else 0,
    }


@router.post("/self/attempts/{attempt_id}/integrity")
def log_self_integrity(
    attempt_id: str,
    payload: IntegrityReportIn,
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    attempt = db.query(CbtSelfAttempt).filter_by(id=attempt_id, student_id=user.id).first()
    if not attempt:
        raise HTTPException(status_code=404, detail="Attempt not found.")
    ex = db.get(CbtSelfExam, attempt.self_exam_id)
    cfg = ex.integrity_config or {}
    max_v = int(cfg.get("max_violations", 10))
    auto_submit = bool(cfg.get("auto_submit_on_limit", False))

    is_info = payload.event_type in {"refresh", "reconnected", "started", "submitted", "camera_ready"}
    if not is_info and attempt.status != "in_progress":
        raise HTTPException(status_code=409, detail="Cannot record violations on a finalized attempt.")
    _log_violation(db, kind="self", exam_id=ex.id, attempt_id=attempt.id, student_id=user.id, event_type=payload.event_type, severity="info" if is_info else payload.severity, details=payload.details)
    action = "logged"
    if not is_info:
        attempt.violation_count = (attempt.violation_count or 0) + 1
        if attempt.violation_count == max_v - 1:
            action = "final_warning"
        elif attempt.violation_count >= max_v:
            if auto_submit and attempt.status == "in_progress":
                _finalize_self_attempt(db, ex, attempt, forced_status="auto_submitted")
                action = "auto_submitted"
            else:
                action = "flagged_for_review"
        else:
            action = "warning"
    db.commit()
    return {"violation_count": attempt.violation_count, "max_violations": max_v, "policy_action": action}


@router.post("/self/attempts/{attempt_id}/submit")
def submit_self_attempt(
    attempt_id: str,
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    attempt = db.query(CbtSelfAttempt).filter_by(id=attempt_id, student_id=user.id).first()
    if not attempt:
        raise HTTPException(status_code=404, detail="Attempt not found.")
    ex = db.get(CbtSelfExam, attempt.self_exam_id)
    if attempt.status in {"submitted", "auto_submitted"}:
        analytics = attempt.analytics or {}
    else:
        now = datetime.now(timezone.utc)
        exp = _utc(attempt.expires_at)
        forced = "auto_submitted" if (exp and now >= exp) else "submitted"
        analytics = _finalize_self_attempt(db, ex, attempt, forced_status=forced)
        db.commit()
    logs = db.query(CbtViolationLog).filter_by(attempt_id=attempt.id).order_by(CbtViolationLog.created_at.asc()).all()
    return {
        "kind": "self",
        "attempt_id": attempt.id,
        "exam_title": ex.title,
        "subject": ex.subject,
        "question_source": ex.question_source,
        "status": attempt.status,
        "score": attempt.score,
        "percentage": attempt.percentage,
        "correct_count": attempt.correct_count,
        "incorrect_count": attempt.incorrect_count,
        "unanswered_count": attempt.unanswered_count,
        "violation_count": attempt.violation_count,
        "analytics": analytics,
        "ai_analysis": attempt.ai_analysis or {},
        "violations": [{"event_type": l.event_type, "severity": l.severity, "details": l.details, "created_at": l.created_at.isoformat()} for l in logs],
    }


@router.get("/self/attempts/{attempt_id}/result")
def get_self_result(
    attempt_id: str,
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    return submit_self_attempt(attempt_id=attempt_id, user=user, db=db) if False else _read_self_result(attempt_id, user, db)


def _read_self_result(attempt_id: str, user: User, db: Session) -> dict:
    attempt = db.query(CbtSelfAttempt).filter_by(id=attempt_id, student_id=user.id).first()
    if not attempt:
        raise HTTPException(status_code=404, detail="Attempt not found.")
    if attempt.status == "in_progress":
        raise HTTPException(status_code=400, detail="Submit the examination before viewing results.")
    ex = db.get(CbtSelfExam, attempt.self_exam_id)
    logs = db.query(CbtViolationLog).filter_by(attempt_id=attempt.id).order_by(CbtViolationLog.created_at.asc()).all()
    return {
        "kind": "self",
        "attempt_id": attempt.id,
        "exam_title": ex.title,
        "subject": ex.subject,
        "question_source": ex.question_source,
        "status": attempt.status,
        "score": attempt.score,
        "percentage": attempt.percentage,
        "correct_count": attempt.correct_count,
        "incorrect_count": attempt.incorrect_count,
        "unanswered_count": attempt.unanswered_count,
        "violation_count": attempt.violation_count,
        "analytics": attempt.analytics or {},
        "ai_analysis": attempt.ai_analysis or {},
        "violations": [{"event_type": l.event_type, "severity": l.severity, "details": l.details, "created_at": l.created_at.isoformat()} for l in logs],
    }


@router.post("/self/attempts/{attempt_id}/ai-analysis")
async def run_self_ai_analysis(
    attempt_id: str,
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    attempt = db.query(CbtSelfAttempt).filter_by(id=attempt_id, student_id=user.id).first()
    if not attempt:
        raise HTTPException(status_code=404, detail="Attempt not found.")
    ex = db.get(CbtSelfExam, attempt.self_exam_id)
    res = await generate_ai_performance_analysis(
        db,
        user_id=user.id,
        subject=ex.subject,
        exam_title=ex.title,
        analytics=attempt.analytics or {},
    )
    if res.get("available"):
        attempt.ai_analysis = res
        db.commit()
    return res


# =====================================================================
# TEACHER QUESTION BANK
# =====================================================================
@router.get("/question-bank")
def list_question_bank(
    subject: str = "",
    topic: str = "",
    difficulty: str = "",
    question_type: str = "",
    user: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
):
    q = db.query(QuestionBankItem).filter_by(owner_id=user.id)
    if subject:
        q = q.filter(QuestionBankItem.subject.ilike(f"%{subject}%"))
    if topic:
        q = q.filter(QuestionBankItem.topic.ilike(f"%{topic}%"))
    if difficulty:
        q = q.filter_by(difficulty=difficulty)
    if question_type:
        q = q.filter_by(question_type=question_type)
    rows = q.order_by(QuestionBankItem.created_at.desc()).limit(300).all()
    return [
        {
            "id": r.id,
            "domain_code": r.domain_code,
            "subject": r.subject,
            "topic": r.topic,
            "learning_outcome": r.learning_outcome,
            "difficulty": r.difficulty,
            "question_type": r.question_type,
            "prompt": r.prompt,
            "options": r.options or [],
            "correct_answer": r.correct_answer,
            "explanation": r.explanation,
            "marks": r.marks,
            "source": r.source,
            "approved": r.approved,
        }
        for r in rows
    ]


@router.post("/question-bank", status_code=status.HTTP_201_CREATED)
def add_question(
    payload: QuestionIn,
    user: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
):
    if payload.question_type not in VALID_Q_TYPES:
        raise HTTPException(status_code=400, detail=f"Invalid question_type. Choose from: {', '.join(sorted(VALID_Q_TYPES))}")
    item = QuestionBankItem(
        owner_id=user.id,
        institution_id=user.institution_id,
        source="teacher",
        approved=True,
        **payload.model_dump(),
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return {"id": item.id, "prompt": item.prompt, "question_type": item.question_type}


@router.post("/question-bank/import", status_code=status.HTTP_201_CREATED)
def import_questions(
    payload: QuestionImportIn,
    user: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
):
    created = 0
    for q in payload.questions[:150]:
        if q.question_type not in VALID_Q_TYPES:
            continue
        db.add(
            QuestionBankItem(
                owner_id=user.id,
                institution_id=user.institution_id,
                source="imported",
                approved=True,
                **q.model_dump(),
            )
        )
        created += 1
    db.commit()
    return {"imported_count": created}


@router.delete("/question-bank/{q_id}")
def delete_question(
    q_id: str,
    user: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
):
    item = db.query(QuestionBankItem).filter_by(id=q_id, owner_id=user.id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Question not found.")
    db.delete(item)
    db.commit()
    return {"status": "deleted"}


@router.post("/question-bank/generate")
async def ai_generate_questions(
    payload: QuestionGenerateIn,
    user: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
):
    """Generate draft questions via real LLM gateway. NEVER auto-publishes or fabricates."""
    rate_limiter.check(f"ai:{user.id}", get_settings().rate_limit_ai_per_min)
    res = await generate_cbt_questions(
        db,
        user_id=user.id,
        subject=payload.subject,
        topics=[payload.topic],
        domain_code="general",
        difficulty=payload.difficulty,
        exam_format=payload.exam_format,
        question_count=payload.question_count,
        use_ai=True,
    )
    if res["question_source"] == "unavailable":
        raise HTTPException(status_code=503, detail=res["source_note"])
    return {
        "provider": res["ai_provider"],
        "model": res["ai_model"],
        "question_source": res["question_source"],
        "approved": False,
        "notice": "Review and verify every draft question and answer key before saving or publishing.",
        "draft_questions": res["questions"],
    }


# =====================================================================
# TEACHER / INSTITUTION TIMED EXAMINATIONS
# =====================================================================
@router.post("", status_code=status.HTTP_201_CREATED)
def create_timed_exam(
    payload: CreateTimedExamIn,
    user: User = Depends(require_role("teacher")),
    db: Session = Depends(get_db),
):
    c = db.query(Classroom).filter_by(id=payload.classroom_id, teacher_id=user.id).first()
    if not c:
        raise HTTPException(status_code=403, detail="Classroom not found or not assigned to you.")

    questions: list[dict] = []
    if payload.question_ids:
        bank_rows = (
            db.query(QuestionBankItem)
            .filter(QuestionBankItem.id.in_(payload.question_ids), QuestionBankItem.owner_id == user.id)
            .all()
        )
        for r in bank_rows:
            questions.append({
                "id": r.id,
                "prompt": r.prompt,
                "question_type": r.question_type,
                "subject": r.subject or payload.subject,
                "topic": r.topic or payload.topic or payload.subject,
                "difficulty": r.difficulty,
                "options": r.options or [],
                "correct_answer": r.correct_answer,
                "explanation": r.explanation,
                "marks": r.marks,
            })

    for idx, iq in enumerate(payload.inline_questions, start=1):
        prompt = str(iq.get("prompt", "")).strip()
        if not prompt:
            continue
        questions.append({
            "id": str(iq.get("id") or f"q{len(questions) + idx}"),
            "prompt": prompt,
            "question_type": iq.get("question_type", "mcq"),
            "subject": iq.get("subject") or payload.subject,
            "topic": iq.get("topic") or payload.topic or payload.subject,
            "difficulty": iq.get("difficulty", "medium"),
            "options": iq.get("options", []),
            "correct_answer": iq.get("correct_answer", iq.get("answer", 0)),
            "explanation": iq.get("explanation", ""),
            "marks": float(iq.get("marks", 1.0)),
        })

    if not questions:
        raise HTTPException(status_code=400, detail="Add at least one question from the question bank or inline.")

    calc_total = sum(float(q.get("marks", 1.0)) for q in questions)
    exam = Examination(
        classroom_id=c.id,
        created_by_id=user.id,
        title=payload.title.strip(),
        subject=payload.subject.strip() or c.subject,
        topic=payload.topic.strip(),
        domain_code=payload.domain_code,
        difficulty_level=payload.difficulty_level,
        instructions=payload.instructions.strip() or "Read each question carefully. Timer runs strictly on the server.",
        scheduled_at=payload.scheduled_at,
        available_from=payload.available_from,
        available_until=payload.available_until,
        duration_minutes=payload.duration_minutes,
        total_marks=round(calc_total, 2) if calc_total else payload.total_marks,
        passing_marks=payload.passing_marks,
        negative_marking=payload.negative_marking,
        status="published",
        results_published=payload.results_published,
        show_explanations=payload.show_explanations,
        proctoring_config={
            "camera_optional": payload.camera_optional,
            "require_camera": payload.require_camera,
            "block_copy_paste": payload.block_copy_paste,
            "strict_mode": True,
        },
        integrity_config={
            "fullscreen": payload.fullscreen,
            "tab_visibility": payload.tab_visibility,
            "randomize": payload.randomize,
            "max_violations": payload.max_violations,
            "auto_submit_on_limit": payload.auto_submit_on_limit,
        },
        questions=questions,
    )
    db.add(exam)
    db.flush()
    for enr in db.query(ClassroomEnrollment).filter_by(classroom_id=c.id).all():
        db.add(
            Notification(
                user_id=enr.student_id,
                category="assessment",
                title=f"New exam scheduled: {exam.title}",
                body=f"{exam.subject} · {len(questions)} questions · {exam.duration_minutes} minutes.",
                link_url="/assessments",
            )
        )
    db.commit()
    db.refresh(exam)
    log_audit(db, actor_id=user.id, actor_role=user.role, action="exam.create", target_type="examination", target_id=exam.id, details={"question_count": len(questions)})
    return {
        "id": exam.id,
        "title": exam.title,
        "question_count": len(questions),
        "duration_minutes": exam.duration_minutes,
        "total_marks": exam.total_marks,
    }


@router.get("/available")
def list_available_exams(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role == "teacher":
        rows = db.query(Examination).filter_by(created_by_id=user.id).order_by(Examination.created_at.desc()).all()
    elif user.role == "student":
        class_ids = [
            e.classroom_id
            for e in db.query(ClassroomEnrollment).filter_by(student_id=user.id).all()
        ]
        rows = (
            db.query(Examination)
            .filter(Examination.classroom_id.in_(class_ids), Examination.status == "published")
            .order_by(Examination.created_at.desc())
            .all()
            if class_ids
            else []
        )
    else:
        rows = []

    out = []
    for ex in rows:
        att = (
            db.query(ExamAttempt).filter_by(exam_id=ex.id, student_id=user.id).first()
            if user.role == "student"
            else None
        )
        out.append({
            "id": ex.id,
            "classroom_id": ex.classroom_id,
            "title": ex.title,
            "subject": ex.subject,
            "topic": ex.topic or "",
            "instructions": ex.instructions or "",
            "duration_minutes": ex.duration_minutes,
            "total_marks": ex.total_marks,
            "passing_marks": ex.passing_marks,
            "negative_marking": ex.negative_marking,
            "question_count": len(ex.questions or []),
            "results_published": bool(ex.results_published),
            "show_explanations": bool(ex.show_explanations),
            "integrity_config": ex.integrity_config or {},
            "proctoring_config": ex.proctoring_config or {},
            "scheduled_at": ex.scheduled_at.isoformat() if ex.scheduled_at else None,
            "my_attempt_id": att.id if att else None,
            "my_attempt_status": att.status if att else None,
            "my_percentage": (
                att.percentage if att and att.status != "in_progress" and ex.results_published else None
            ),
            "integrity_notice": "Browser fullscreen & tab-visibility monitoring records basic telemetry only and cannot prevent external devices.",
        })
    return out


@router.post("/{exam_id}/start")
def start_exam_attempt(
    exam_id: str,
    payload: StartAttemptIn,
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    ex = db.get(Examination, exam_id)
    if not ex:
        raise HTTPException(status_code=404, detail="Examination not found.")
    if not db.query(ClassroomEnrollment).filter_by(classroom_id=ex.classroom_id, student_id=user.id).first():
        raise HTTPException(status_code=403, detail="You are not enrolled in this examination's classroom.")
    if not payload.acknowledged_integrity:
        raise HTTPException(status_code=400, detail="Please acknowledge the examination instructions and monitoring notice before starting.")

    now = datetime.now(timezone.utc)
    existing = db.query(ExamAttempt).filter_by(exam_id=ex.id, student_id=user.id).first()
    if existing:
        exp = _utc(existing.expires_at)
        if existing.status == "in_progress" and exp and now >= exp:
            _finalize_teacher_attempt(db, ex, existing, forced_status="auto_submitted")
            db.commit()
        if existing.status != "in_progress":
            return {
                "attempt_id": existing.id,
                "status": existing.status,
                "results_published": bool(ex.results_published),
                "score": existing.score if ex.results_published else None,
                "percentage": existing.percentage if ex.results_published else None,
                "analytics": existing.analytics if ex.results_published else {},
                "questions": [],
            }
        # Resume without resetting expires_at!
        existing.refresh_count = (existing.refresh_count or 0) + 1
        _log_violation(db, kind="teacher", exam_id=ex.id, attempt_id=existing.id, student_id=user.id, event_type="refresh", severity="info", details=f"Session restored (count={existing.refresh_count})")
        db.commit()
        return _serialize_session_payload(
            attempt=existing,
            exam_id=ex.id,
            title=ex.title,
            subject=ex.subject,
            instructions=ex.instructions or "",
            duration_minutes=ex.duration_minutes,
            total_marks=ex.total_marks,
            negative_marking=ex.negative_marking,
            questions=ex.questions or [],
            integrity_config=ex.integrity_config or {},
            proctoring_config=ex.proctoring_config or {},
            candidate_name=user.full_name,
            candidate_zeno_id=user.zeno_id or "",
            kind="teacher",
        )

    q_ids = [q["id"] for q in (ex.questions or [])]
    if (ex.integrity_config or {}).get("randomize", True):
        random.shuffle(q_ids)
    expires_at = now + timedelta(minutes=max(1, ex.duration_minutes))

    attempt = ExamAttempt(
        exam_id=ex.id,
        student_id=user.id,
        started_at=now,
        expires_at=expires_at,
        acknowledged_integrity=True,
        camera_consented=payload.camera_consented,
        question_order=q_ids,
        visited_ids=[q_ids[0]] if q_ids else [],
        answers={},
        status="in_progress",
    )
    db.add(attempt)
    db.flush()
    _log_violation(db, kind="teacher", exam_id=ex.id, attempt_id=attempt.id, student_id=user.id, event_type="started", severity="info", details="Examination started")
    db.commit()
    db.refresh(attempt)
    return _serialize_session_payload(
        attempt=attempt,
        exam_id=ex.id,
        title=ex.title,
        subject=ex.subject,
        instructions=ex.instructions or "",
        duration_minutes=ex.duration_minutes,
        total_marks=ex.total_marks,
        negative_marking=ex.negative_marking,
        questions=ex.questions or [],
        integrity_config=ex.integrity_config or {},
        proctoring_config=ex.proctoring_config or {},
        candidate_name=user.full_name,
        candidate_zeno_id=user.zeno_id or "",
        kind="teacher",
    )


@router.patch("/attempts/{attempt_id}/answers")
def autosave_answers(
    attempt_id: str,
    payload: SaveAnswersIn,
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    return autosave_teacher_state(attempt_id, SaveCbtStateIn(answers=payload.answers), user, db)


@router.patch("/attempts/{attempt_id}/state")
def autosave_teacher_state(
    attempt_id: str,
    payload: SaveCbtStateIn,
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    attempt = db.query(ExamAttempt).filter_by(id=attempt_id, student_id=user.id).first()
    if not attempt:
        raise HTTPException(status_code=404, detail="Attempt not found.")
    ex = db.get(Examination, attempt.exam_id)
    if attempt.status != "in_progress":
        raise HTTPException(status_code=409, detail="Attempt is already submitted.")

    now = datetime.now(timezone.utc)
    exp = _utc(attempt.expires_at)
    if exp and now >= exp:
        _finalize_teacher_attempt(db, ex, attempt, forced_status="auto_submitted")
        db.commit()
        return {"status": "auto_submitted", "remaining_seconds": 0, "score": attempt.score, "percentage": attempt.percentage}

    _apply_state_patch(attempt, payload)
    db.commit()
    return {
        "status": "in_progress",
        "saved_count": len(attempt.answers or {}),
        "server_time": now.isoformat(),
        "remaining_seconds": max(0, int((exp - now).total_seconds())) if exp else 0,
    }


@router.post("/attempts/{attempt_id}/integrity")
def log_attempt_integrity(
    attempt_id: str,
    payload: IntegrityReportIn,
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    attempt = db.query(ExamAttempt).filter_by(id=attempt_id, student_id=user.id).first()
    if not attempt:
        raise HTTPException(status_code=404, detail="Attempt not found.")
    ex = db.get(Examination, attempt.exam_id)
    cfg = ex.integrity_config or {}
    max_v = int(cfg.get("max_violations", 3))
    auto_submit = bool(cfg.get("auto_submit_on_limit", False))

    is_info = payload.event_type in {"refresh", "reconnected", "started", "submitted", "camera_ready"}
    if not is_info and attempt.status != "in_progress":
        raise HTTPException(status_code=409, detail="Cannot record violations on a finalized attempt.")
    _log_violation(db, kind="teacher", exam_id=ex.id, attempt_id=attempt.id, student_id=user.id, event_type=payload.event_type, severity="info" if is_info else payload.severity, details=payload.details)

    action = "logged"
    if not is_info:
        attempt.violation_count = (attempt.violation_count or 0) + 1
        if attempt.violation_count == max_v - 1:
            action = "final_warning"
        elif attempt.violation_count >= max_v:
            if auto_submit and attempt.status == "in_progress":
                _finalize_teacher_attempt(db, ex, attempt, forced_status="auto_submitted")
                action = "auto_submitted"
            else:
                action = "flagged_for_review"
        else:
            action = "warning"

    db.commit()
    return {
        "violation_count": attempt.violation_count,
        "max_violations": max_v,
        "policy_action": action,
        "note": "Basic browser telemetry logged; does not guarantee cheat prevention.",
    }


@router.post("/attempts/{attempt_id}/submit")
def submit_exam_attempt(
    attempt_id: str,
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    attempt = db.query(ExamAttempt).filter_by(id=attempt_id, student_id=user.id).first()
    if not attempt:
        raise HTTPException(status_code=404, detail="Attempt not found.")
    ex = db.get(Examination, attempt.exam_id)
    if attempt.status in {"submitted", "auto_submitted"}:
        analytics = attempt.analytics or {}
    else:
        now = datetime.now(timezone.utc)
        exp = _utc(attempt.expires_at)
        forced = "auto_submitted" if (exp and now >= exp) else "submitted"
        analytics = _finalize_teacher_attempt(db, ex, attempt, forced_status=forced)
        db.commit()

    if not ex.results_published:
        return {
            "kind": "teacher",
            "attempt_id": attempt.id,
            "exam_title": ex.title,
            "subject": ex.subject,
            "status": attempt.status,
            "results_published": False,
            "message": "Your examination was submitted successfully. Results will appear once published by your teacher.",
        }

    logs = db.query(CbtViolationLog).filter_by(attempt_id=attempt.id).order_by(CbtViolationLog.created_at.asc()).all()
    if not ex.show_explanations and analytics.get("breakdown"):
        analytics = dict(analytics)
        analytics["breakdown"] = [
            {k: v for k, v in b.items() if k not in {"expected", "explanation"}}
            for b in analytics["breakdown"]
        ]
    return {
        "kind": "teacher",
        "attempt_id": attempt.id,
        "exam_title": ex.title,
        "subject": ex.subject,
        "status": attempt.status,
        "results_published": True,
        "score": attempt.score,
        "percentage": attempt.percentage,
        "correct_count": attempt.correct_count,
        "incorrect_count": attempt.incorrect_count,
        "unanswered_count": attempt.unanswered_count,
        "violation_count": attempt.violation_count,
        "analytics": analytics,
        "ai_analysis": attempt.ai_analysis or {},
        "teacher_feedback": attempt.teacher_feedback or "",
        "violations": [{"event_type": l.event_type, "severity": l.severity, "details": l.details, "created_at": l.created_at.isoformat()} for l in logs],
    }


@router.get("/attempts/{attempt_id}/result")
def get_teacher_attempt_result(
    attempt_id: str,
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    attempt = db.query(ExamAttempt).filter_by(id=attempt_id, student_id=user.id).first()
    if not attempt:
        raise HTTPException(status_code=404, detail="Attempt not found.")
    if attempt.status == "in_progress":
        raise HTTPException(status_code=400, detail="Submit the examination before viewing results.")
    return submit_exam_attempt(attempt_id=attempt_id, user=user, db=db)


@router.post("/attempts/{attempt_id}/ai-analysis")
async def run_teacher_ai_analysis(
    attempt_id: str,
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    attempt = db.query(ExamAttempt).filter_by(id=attempt_id, student_id=user.id).first()
    if not attempt:
        raise HTTPException(status_code=404, detail="Attempt not found.")
    ex = db.get(Examination, attempt.exam_id)
    if not ex.results_published:
        raise HTTPException(status_code=403, detail="Results are not published yet.")
    res = await generate_ai_performance_analysis(
        db, user_id=user.id, subject=ex.subject, exam_title=ex.title, analytics=attempt.analytics or {}
    )
    if res.get("available"):
        attempt.ai_analysis = res
        db.commit()
    return res


@router.post("/attempts/{attempt_id}/evaluate")
def teacher_evaluate_descriptive(
    attempt_id: str,
    payload: ManualEvalIn,
    user: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
):
    import math

    attempt = db.get(ExamAttempt, attempt_id)
    if not attempt:
        raise HTTPException(status_code=404, detail="Attempt not found.")
    ex = db.get(Examination, attempt.exam_id)
    if user.role == "teacher" and ex.created_by_id != user.id:
        raise HTTPException(status_code=403, detail="Not authorized to evaluate this attempt.")
    q_marks = {q["id"]: float(q.get("marks", 1.0)) for q in (ex.questions or [])}
    sanitized: dict[str, float] = {}
    for qid, val in payload.manual_scores.items():
        if not math.isfinite(val) or val < 0:
            raise HTTPException(status_code=400, detail=f"Invalid score for question {qid}.")
        if qid not in q_marks:
            raise HTTPException(status_code=400, detail=f"Unknown question ID: {qid}.")
        if val > q_marks[qid]:
            raise HTTPException(status_code=400, detail=f"Score for {qid} exceeds max marks ({q_marks[qid]}).")
        sanitized[qid] = float(val)
    merged = dict(attempt.manual_scores or {})
    merged.update(sanitized)
    attempt.manual_scores = merged
    if payload.teacher_feedback:
        attempt.teacher_feedback = payload.teacher_feedback.strip()
    analytics = _finalize_teacher_attempt(db, ex, attempt, forced_status=attempt.status if attempt.status != "in_progress" else "submitted")
    db.commit()
    return {"attempt_id": attempt.id, "score": attempt.score, "percentage": attempt.percentage, "analytics": analytics}


@router.post("/{exam_id}/publish-results")
def toggle_publish_results(
    exam_id: str,
    published: bool = True,
    user: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
):
    ex = db.get(Examination, exam_id)
    if not ex:
        raise HTTPException(status_code=404, detail="Examination not found.")
    if user.role == "teacher" and ex.created_by_id != user.id:
        raise HTTPException(status_code=403, detail="Not authorized.")
    ex.results_published = published
    db.commit()
    return {"exam_id": ex.id, "results_published": ex.results_published}


@router.get("/{exam_id}/attempts/{attempt_id}/violations")
def teacher_view_violations(
    exam_id: str,
    attempt_id: str,
    user: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
):
    ex = db.get(Examination, exam_id)
    if not ex:
        raise HTTPException(status_code=404, detail="Examination not found.")
    if user.role == "teacher" and ex.created_by_id != user.id:
        raise HTTPException(status_code=403, detail="Not authorized.")
    logs = db.query(CbtViolationLog).filter_by(exam_id=exam_id, attempt_id=attempt_id).order_by(CbtViolationLog.created_at.asc()).all()
    return [{"event_type": l.event_type, "severity": l.severity, "details": l.details, "created_at": l.created_at.isoformat()} for l in logs]


@router.get("/{exam_id}/results")
def teacher_exam_results(
    exam_id: str,
    user: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
):
    ex = db.get(Examination, exam_id)
    if not ex:
        raise HTTPException(status_code=404, detail="Examination not found.")
    if user.role == "teacher" and ex.created_by_id != user.id:
        raise HTTPException(status_code=403, detail="Not authorized for this exam.")
    attempts = db.query(ExamAttempt).filter_by(exam_id=ex.id).all()
    rows = []
    for a in attempts:
        st = db.get(User, a.student_id)
        rows.append({
            "attempt_id": a.id,
            "student_name": st.full_name if st else "Student",
            "student_zeno_id": st.zeno_id if st else "",
            "status": a.status,
            "score": a.score,
            "percentage": a.percentage,
            "correct_count": a.correct_count,
            "incorrect_count": a.incorrect_count,
            "unanswered_count": a.unanswered_count,
            "violation_count": a.violation_count,
            "pending_manual_review": (a.analytics or {}).get("pending_manual_review", 0),
            "submitted_at": a.submitted_at.isoformat() if a.submitted_at else None,
        })
    avg_pct = round(sum(r["percentage"] for r in rows) / len(rows), 1) if rows else 0.0
    return {
        "exam_id": ex.id,
        "title": ex.title,
        "results_published": bool(ex.results_published),
        "attempts_count": len(rows),
        "average_percentage": avg_pct,
        "flagged_attempts": sum(1 for r in rows if r["violation_count"] > 0),
        "results": rows,
    }


def _csv_safe(val: object) -> str:
    """Prevent spreadsheet formula injection (CSV Injection / CWE-1236)."""
    s = "" if val is None else str(val)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{s}"
    return s


@router.get("/{exam_id}/report.csv")
def export_exam_report_csv(
    exam_id: str,
    user: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
):
    data = teacher_exam_results(exam_id=exam_id, user=user, db=db)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Candidate Name", "ZENO ID", "Status", "Score", "Percentage", "Correct", "Incorrect", "Unanswered", "Integrity Violations", "Submitted At"])
    for r in data["results"]:
        writer.writerow([
            _csv_safe(r["student_name"]), _csv_safe(r["student_zeno_id"]), _csv_safe(r["status"]), r["score"],
            r["percentage"], r["correct_count"], r["incorrect_count"],
            r["unanswered_count"], r["violation_count"], _csv_safe(r["submitted_at"] or ""),
        ])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="exam-report-{exam_id[:8]}.csv"'},
    )
