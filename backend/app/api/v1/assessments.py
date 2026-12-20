from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_role
from app.models.career_models import Competency
from app.models.core_models import Notification, User
from app.models.ecosystem_models import UserMemory
from app.models.learning_models import Assessment, AssessmentAttempt, Recommendation, SkillProficiency

router = APIRouter(prefix="/assessments", tags=["assessments"])


class AttemptIn(BaseModel):
    answers: dict[str, int]  # {question_id: selected_option_index}


def _score_level(score: float) -> str:
    if score >= 85:
        return "advanced"
    if score >= 70:
        return "proficient"
    if score >= 45:
        return "developing"
    return "foundational"


@router.get("")
def list_assessments(domain: str = "", db: Session = Depends(get_db)):
    q = db.query(Assessment)
    if domain:
        q = q.filter(Assessment.domain_code == domain)
    rows = q.all()
    # NEVER expose correct answer indices before attempt submission
    return [
        {
            "id": a.id,
            "code": a.code,
            "title": a.title,
            "domain_code": a.domain_code,
            "competency_code": a.competency_code,
            "assessment_type": a.assessment_type,
            "difficulty": a.difficulty,
            "duration_minutes": a.duration_minutes,
            "description": a.description,
            "questions": [
                {"id": q["id"], "topic": q.get("topic", ""), "prompt": q["prompt"], "options": q["options"]}
                for q in (a.questions or [])
            ],
        }
        for a in rows
    ]


@router.post("/{assessment_id}/attempt")
def submit_attempt(
    assessment_id: str,
    payload: AttemptIn,
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    a = db.get(Assessment, assessment_id)
    if not a:
        raise HTTPException(status_code=404, detail="Assessment not found.")
    questions = a.questions or []
    if not questions:
        raise HTTPException(status_code=400, detail="Assessment has no questions.")

    correct = 0
    weak_topics: list[str] = []
    breakdown = []
    for q in questions:
        qid = q["id"]
        selected = payload.answers.get(qid)
        expected = q["answer"]
        is_ok = selected == expected
        if is_ok:
            correct += 1
        elif q.get("topic") and q["topic"] not in weak_topics:
            weak_topics.append(q["topic"])
        breakdown.append({
            "question_id": qid,
            "correct": is_ok,
            "selected": selected,
            "expected": expected,
            "explanation": q.get("explanation", ""),
        })

    score_pct = round((correct / len(questions)) * 100.0, 1)
    feedback = (
        "Strong demonstrated mastery! Continue building applied projects to maintain proficiency."
        if score_pct >= 75
        else f"Gaps identified in: {', '.join(weak_topics) or a.competency_code}. ZENO has flagged targeted revision for your daily plan."
    )

    attempt = AssessmentAttempt(
        assessment_id=a.id,
        student_id=user.id,
        answers=payload.answers,
        score_percent=score_pct,
        correct_count=correct,
        total_questions=len(questions),
        weak_topics=weak_topics,
        feedback=feedback,
    )
    db.add(attempt)

    comp = db.query(Competency).filter_by(code=a.competency_code).first()
    prof = db.query(SkillProficiency).filter_by(student_id=user.id, competency_code=a.competency_code).first()
    if not prof:
        prof = SkillProficiency(
            student_id=user.id,
            competency_code=a.competency_code,
            competency_name=comp.name if comp else a.competency_code,
            proficiency_score=score_pct,
            level=_score_level(score_pct),
            evidence_count=1,
            weaknesses=weak_topics,
            last_assessed_at=datetime.now(timezone.utc),
        )
        db.add(prof)
    else:
        # Weighted running update emphasizing recent demonstrated evidence
        prof.proficiency_score = round((prof.proficiency_score * 0.35) + (score_pct * 0.65), 1)
        prof.level = _score_level(prof.proficiency_score)
        prof.evidence_count += 1
        prof.weaknesses = weak_topics
        prof.last_assessed_at = datetime.now(timezone.utc)

    # Low assessment score triggers explainable recommendation + mentor memory hint
    if score_pct < 60:
        weak_str = ", ".join(weak_topics) or a.title
        db.add(
            Recommendation(
                student_id=user.id,
                category="weakness",
                observation=f"You scored {score_pct}% on '{a.title}', missing concepts in {weak_str}.",
                why_it_matters=f"{prof.competency_name} is a foundational building block; advancing without resolving these gaps slows future progress.",
                suggested_action=f"Spend 35 minutes revising {weak_str} and regenerate your daily plan so remediation is scheduled automatically.",
                action_payload={"route": "/today", "competency_code": a.competency_code},
            )
        )
        db.add(
            UserMemory(
                user_id=user.id,
                category="struggle",
                content=f"Needs extra practice in {prof.competency_name} (specifically: {weak_str}; scored {score_pct}%).",
                source="assessment_derived",
                approved_by_user=True,
                is_active=True,
            )
        )
        db.add(
            Notification(
                user_id=user.id,
                category="assessment",
                title="Weakness detected — plan adaptation ready",
                body=f"{a.title}: {score_pct}%. Review recommended topics in Today's Mission.",
                link_url="/today",
            )
        )

    db.commit()
    return {
        "attempt_id": attempt.id,
        "score_percent": score_pct,
        "correct_count": correct,
        "total_questions": len(questions),
        "level": prof.level,
        "weak_topics": weak_topics,
        "feedback": feedback,
        "breakdown": breakdown,
    }


@router.get("/skills")
def list_skills(user: User = Depends(require_role("student")), db: Session = Depends(get_db)):
    rows = db.query(SkillProficiency).filter_by(student_id=user.id).order_by(SkillProficiency.proficiency_score.desc()).all()
    return [
        {
            "competency_code": p.competency_code,
            "competency_name": p.competency_name,
            "proficiency_score": p.proficiency_score,
            "level": p.level,
            "evidence_count": p.evidence_count,
            "weaknesses": p.weaknesses or [],
            "last_assessed_at": p.last_assessed_at.isoformat() if p.last_assessed_at else None,
        }
        for p in rows
    ]
