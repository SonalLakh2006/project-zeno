from __future__ import annotations

from datetime import date

from sqlalchemy import JSON, Date, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.security import new_uuid
from app.models.core_models import TimestampMixin


class EducationDomain(Base, TimestampMixin):
    __tablename__ = "education_domains"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(60), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    icon: Mapped[str] = mapped_column(String(40), default="book")
    display_order: Mapped[int] = mapped_column(Integer, default=0)

    systems: Mapped[list[EducationSystem]] = relationship(back_populates="domain", cascade="all, delete-orphan")


class EducationSystem(Base, TimestampMixin):
    __tablename__ = "education_systems"
    __table_args__ = (UniqueConstraint("domain_id", "code", name="uq_domain_system_code"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    domain_id: Mapped[str] = mapped_column(String(36), ForeignKey("education_domains.id", ondelete="CASCADE"))
    code: Mapped[str] = mapped_column(String(60), nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    country: Mapped[str] = mapped_column(String(80), default="Global")
    streams_or_branches: Mapped[list] = mapped_column(JSON, default=list)
    typical_subjects: Mapped[list] = mapped_column(JSON, default=list)

    domain: Mapped[EducationDomain] = relationship(back_populates="systems")


class Competency(Base, TimestampMixin):
    __tablename__ = "competencies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    domain_code: Mapped[str] = mapped_column(String(60), default="general", index=True)
    category: Mapped[str] = mapped_column(String(60), default="core")  # programming|math|science|medical|commerce|law|humanities|defence|communication|career
    description: Mapped[str] = mapped_column(Text, default="")
    difficulty: Mapped[str] = mapped_column(String(20), default="beginner")  # beginner|intermediate|advanced
    estimated_hours: Mapped[int] = mapped_column(Integer, default=8)
    resources: Mapped[list] = mapped_column(JSON, default=list)


class CompetencyPrerequisite(Base):
    __tablename__ = "competency_prerequisites"
    __table_args__ = (UniqueConstraint("competency_id", "prerequisite_id", name="uq_comp_prereq"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    competency_id: Mapped[str] = mapped_column(String(36), ForeignKey("competencies.id", ondelete="CASCADE"), index=True)
    prerequisite_id: Mapped[str] = mapped_column(String(36), ForeignKey("competencies.id", ondelete="CASCADE"), index=True)
    strength: Mapped[str] = mapped_column(String(20), default="required")  # required|recommended


class CareerPathway(Base, TimestampMixin):
    __tablename__ = "career_pathways"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    domain_code: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    country: Mapped[str] = mapped_column(String(80), default="India")
    summary: Mapped[str] = mapped_column(Text, default="")
    eligibility_summary: Mapped[str] = mapped_column(Text, default="")
    required_qualifications: Mapped[list] = mapped_column(JSON, default=list)
    required_exams: Mapped[list] = mapped_column(JSON, default=list)
    required_subjects: Mapped[list] = mapped_column(JSON, default=list)
    alternative_pathways: Mapped[list] = mapped_column(JSON, default=list)
    potential_obstacles: Mapped[list] = mapped_column(JSON, default=list)
    official_sources: Mapped[list] = mapped_column(JSON, default=list)
    keywords: Mapped[list] = mapped_column(JSON, default=list)
    estimated_months: Mapped[int] = mapped_column(Integer, default=12)

    stages: Mapped[list[PathwayStage]] = relationship(
        back_populates="pathway", order_by="PathwayStage.stage_order", cascade="all, delete-orphan"
    )


class PathwayStage(Base):
    __tablename__ = "pathway_stages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    pathway_id: Mapped[str] = mapped_column(String(36), ForeignKey("career_pathways.id", ondelete="CASCADE"), index=True)
    stage_order: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    estimated_weeks: Mapped[int] = mapped_column(Integer, default=6)
    competency_codes: Mapped[list] = mapped_column(JSON, default=list)
    milestones: Mapped[list] = mapped_column(JSON, default=list)
    projects: Mapped[list] = mapped_column(JSON, default=list)
    exams: Mapped[list] = mapped_column(JSON, default=list)

    pathway: Mapped[CareerPathway] = relationship(back_populates="stages")


class StudentGoal(Base, TimestampMixin):
    __tablename__ = "student_goals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    student_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    pathway_code: Mapped[str] = mapped_column(String(80), nullable=False)
    target_title: Mapped[str] = mapped_column(String(180), nullable=False)
    country: Mapped[str] = mapped_column(String(80), default="India")
    status: Mapped[str] = mapped_column(String(30), default="active", index=True)  # draft|active|archived
    target_date: Mapped[date | None] = mapped_column(Date, nullable=True)


class Roadmap(Base, TimestampMixin):
    __tablename__ = "roadmaps"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    student_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    goal_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("student_goals.id", ondelete="SET NULL"), nullable=True)
    pathway_code: Mapped[str] = mapped_column(String(80), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    current_position: Mapped[str] = mapped_column(String(255), default="")
    readiness_score: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(30), default="draft", index=True)  # draft|active|archived
    change_summary: Mapped[dict] = mapped_column(JSON, default=dict)
    estimated_total_weeks: Mapped[int] = mapped_column(Integer, default=24)

    milestones: Mapped[list[RoadmapMilestone]] = relationship(
        back_populates="roadmap", order_by="RoadmapMilestone.stage_order, RoadmapMilestone.sort_order", cascade="all, delete-orphan"
    )


class RoadmapMilestone(Base, TimestampMixin):
    __tablename__ = "roadmap_milestones"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    roadmap_id: Mapped[str] = mapped_column(String(36), ForeignKey("roadmaps.id", ondelete="CASCADE"), index=True)
    stage_order: Mapped[int] = mapped_column(Integer, default=1)
    stage_title: Mapped[str] = mapped_column(String(180), default="")
    sort_order: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    competency_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    milestone_type: Mapped[str] = mapped_column(String(40), default="learning")  # learning|project|exam|assessment
    status: Mapped[str] = mapped_column(String(30), default="not_started")  # not_started|in_progress|completed
    estimated_hours: Mapped[int] = mapped_column(Integer, default=4)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    prerequisites: Mapped[list] = mapped_column(JSON, default=list)
    resources: Mapped[list] = mapped_column(JSON, default=list)

    roadmap: Mapped[Roadmap] = relationship(back_populates="milestones")
