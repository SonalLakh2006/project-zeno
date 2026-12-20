from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    JSON,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.security import new_uuid
from app.models.core_models import TimestampMixin, utcnow


class DailyPlan(Base, TimestampMixin):
    __tablename__ = "daily_plans"
    __table_args__ = (UniqueConstraint("student_id", "plan_date", name="uq_student_plan_date"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    student_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    plan_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    total_planned_minutes: Mapped[int] = mapped_column(Integer, default=120)
    adaptation_notes: Mapped[str] = mapped_column(Text, default="")
    generation_metadata: Mapped[dict] = mapped_column(JSON, default=dict)

    tasks: Mapped[list[DailyTask]] = relationship(
        back_populates="plan", order_by="DailyTask.priority_order", cascade="all, delete-orphan"
    )


class DailyTask(Base, TimestampMixin):
    __tablename__ = "daily_tasks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    plan_id: Mapped[str] = mapped_column(String(36), ForeignKey("daily_plans.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    competency_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    subject: Mapped[str] = mapped_column(String(120), default="General")
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    learning_objective: Mapped[str] = mapped_column(Text, default="")
    why_it_matters: Mapped[str] = mapped_column(Text, default="")
    estimated_minutes: Mapped[int] = mapped_column(Integer, default=30)
    actual_minutes: Mapped[int] = mapped_column(Integer, default=0)
    difficulty: Mapped[str] = mapped_column(String(20), default="beginner")  # beginner|intermediate|advanced
    source_type: Mapped[str] = mapped_column(String(30), default="career")  # career|academic|revision|assessment_remediation|communication|custom
    status: Mapped[str] = mapped_column(String(30), default="not_started")  # not_started|in_progress|completed|partially_completed|difficult|rescheduled
    incompletion_reason: Mapped[str] = mapped_column(Text, default="")
    adaptation_action: Mapped[str] = mapped_column(String(60), default="")  # carried_forward|split_smaller|rescheduled|reduced_difficulty|prerequisite_review
    priority_order: Mapped[int] = mapped_column(Integer, default=1)
    resources: Mapped[list] = mapped_column(JSON, default=list)
    checklist: Mapped[list] = mapped_column(JSON, default=list)
    expected_outcome: Mapped[str] = mapped_column(Text, default="")
    assessment_criteria: Mapped[str] = mapped_column(Text, default="")

    plan: Mapped[DailyPlan] = relationship(back_populates="tasks")


class TaskSession(Base):
    __tablename__ = "task_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    task_id: Mapped[str] = mapped_column(String(36), ForeignKey("daily_tasks.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    minutes_spent: Mapped[int] = mapped_column(Integer, default=0)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SpacedRepetitionItem(Base, TimestampMixin):
    __tablename__ = "spaced_repetition_items"
    __table_args__ = (UniqueConstraint("student_id", "competency_code", name="uq_sr_student_comp"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    student_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    competency_code: Mapped[str] = mapped_column(String(80), nullable=False)
    interval_days: Mapped[int] = mapped_column(Integer, default=1)
    ease_factor: Mapped[float] = mapped_column(Float, default=2.5)
    repetitions: Mapped[int] = mapped_column(Integer, default=0)
    next_review_date: Mapped[date] = mapped_column(Date, nullable=False)


class Recommendation(Base, TimestampMixin):
    __tablename__ = "recommendations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    student_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(40), default="learning")  # prerequisite|weakness|deadline|opportunity|roadmap
    observation: Mapped[str] = mapped_column(Text, nullable=False)
    why_it_matters: Mapped[str] = mapped_column(Text, nullable=False)
    suggested_action: Mapped[str] = mapped_column(Text, nullable=False)
    action_payload: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|accepted|rejected


class Assessment(Base, TimestampMixin):
    __tablename__ = "assessments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    domain_code: Mapped[str] = mapped_column(String(60), default="general")
    competency_code: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    assessment_type: Mapped[str] = mapped_column(String(40), default="skill")  # diagnostic|subject|skill|revision|competitive
    difficulty: Mapped[str] = mapped_column(String(20), default="beginner")
    duration_minutes: Mapped[int] = mapped_column(Integer, default=15)
    description: Mapped[str] = mapped_column(Text, default="")
    questions: Mapped[list] = mapped_column(JSON, default=list)


class AssessmentAttempt(Base, TimestampMixin):
    __tablename__ = "assessment_attempts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    assessment_id: Mapped[str] = mapped_column(String(36), ForeignKey("assessments.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    answers: Mapped[dict] = mapped_column(JSON, default=dict)
    score_percent: Mapped[float] = mapped_column(Float, default=0.0)
    correct_count: Mapped[int] = mapped_column(Integer, default=0)
    total_questions: Mapped[int] = mapped_column(Integer, default=0)
    weak_topics: Mapped[list] = mapped_column(JSON, default=list)
    feedback: Mapped[str] = mapped_column(Text, default="")


class SkillProficiency(Base, TimestampMixin):
    __tablename__ = "skill_proficiencies"
    __table_args__ = (UniqueConstraint("student_id", "competency_code", name="uq_student_comp_prof"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    student_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    competency_code: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    competency_name: Mapped[str] = mapped_column(String(150), default="")
    proficiency_score: Mapped[float] = mapped_column(Float, default=0.0)  # 0..100 evidence-backed
    level: Mapped[str] = mapped_column(String(30), default="unassessed")  # unassessed|foundational|developing|proficient|advanced
    evidence_count: Mapped[int] = mapped_column(Integer, default=0)
    weaknesses: Mapped[list] = mapped_column(JSON, default=list)
    last_assessed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
