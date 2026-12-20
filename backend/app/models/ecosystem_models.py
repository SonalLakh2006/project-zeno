from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.security import new_uuid
from app.models.core_models import TimestampMixin, utcnow


# --- AI Mentor & Memory ---
class Conversation(Base, TimestampMixin):
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200), default="New conversation")
    summary: Mapped[str] = mapped_column(Text, default="")
    attached_document_ids: Mapped[list] = mapped_column(JSON, default=list)


class AIUsageLog(Base):
    __tablename__ = "ai_usage_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    feature: Mapped[str] = mapped_column(String(40), default="mentor")  # mentor|news_explain|question_gen|health
    provider: Mapped[str] = mapped_column(String(40), default="")
    model: Mapped[str] = mapped_column(String(100), default="")
    prompt_chars: Mapped[int] = mapped_column(Integer, default=0)
    completion_chars: Mapped[int] = mapped_column(Integer, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="ok")  # ok|error|fallback
    error_code: Mapped[str] = mapped_column(String(60), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class ConversationMessage(Base):
    __tablename__ = "conversation_messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    conversation_id: Mapped[str] = mapped_column(String(36), ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20), nullable=False)  # user|assistant|system|tool
    content: Mapped[str] = mapped_column(Text, nullable=False)
    provider: Mapped[str] = mapped_column(String(40), default="")
    model: Mapped[str] = mapped_column(String(80), default="")
    sources: Mapped[list] = mapped_column(JSON, default=list)
    tool_events: Mapped[list] = mapped_column(JSON, default=list)
    feedback: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 1|-1|None
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class UserMemory(Base, TimestampMixin):
    __tablename__ = "user_memories"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(40), default="context")  # struggle|preference|goal|achievement|context
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(30), default="user_explicit")  # user_explicit|mentor_suggested|assessment_derived
    approved_by_user: Mapped[bool] = mapped_column(Boolean, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


# --- Academics & Teacher Portal ---
class Classroom(Base, TimestampMixin):
    __tablename__ = "classrooms"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    institution_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("institutions.id", ondelete="SET NULL"), nullable=True, index=True)
    teacher_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    subject: Mapped[str] = mapped_column(String(120), nullable=False)
    grade_or_semester: Mapped[str] = mapped_column(String(60), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    invite_code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)


class ClassroomEnrollment(Base):
    __tablename__ = "classroom_enrollments"
    __table_args__ = (UniqueConstraint("classroom_id", "student_id", name="uq_classroom_student"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    classroom_id: Mapped[str] = mapped_column(String(36), ForeignKey("classrooms.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    enrolled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AcademicSubject(Base, TimestampMixin):
    __tablename__ = "academic_subjects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    student_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    code: Mapped[str] = mapped_column(String(40), default="")
    semester_or_class: Mapped[str] = mapped_column(String(60), default="")
    syllabus_summary: Mapped[str] = mapped_column(Text, default="")
    exam_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    target_score: Mapped[str] = mapped_column(String(40), default="")


class AcademicRecord(Base, TimestampMixin):
    __tablename__ = "academic_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    student_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    institution_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    subject_name: Mapped[str] = mapped_column(String(150), nullable=False)
    record_type: Mapped[str] = mapped_column(String(40), default="exam_mark")  # internal_mark|exam_mark|assignment|attendance|semester_gpa
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    recorded_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    provenance: Mapped[str] = mapped_column(String(40), default="self_reported")  # self_reported|teacher_submitted|institution_verified|officially_verified
    verification_status: Mapped[str] = mapped_column(String(30), default="verified")  # pending_verification|verified|rejected
    source_document_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    submitted_by_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class UploadedDocument(Base, TimestampMixin):
    __tablename__ = "uploaded_documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    owner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    doc_type: Mapped[str] = mapped_column(String(40), default="general")  # syllabus|marksheet|certificate|assignment|project|material
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    content_type: Mapped[str] = mapped_column(String(100), default="application/octet-stream")
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str] = mapped_column(String(64), default="")
    extraction_status: Mapped[str] = mapped_column(String(40), default="pending")  # extracted|extraction_unavailable|failed
    extracted_text: Mapped[str] = mapped_column(Text, default="")
    extracted_fields: Mapped[dict] = mapped_column(JSON, default=dict)
    verification_status: Mapped[str] = mapped_column(String(30), default="pending_verification")  # pending_verification|verified|rejected


class LearningMaterial(Base, TimestampMixin):
    __tablename__ = "learning_materials"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    classroom_id: Mapped[str] = mapped_column(String(36), ForeignKey("classrooms.id", ondelete="CASCADE"), index=True)
    uploaded_by_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    subject: Mapped[str] = mapped_column(String(120), default="")
    unit: Mapped[str] = mapped_column(String(120), default="")
    topic: Mapped[str] = mapped_column(String(150), default="")
    material_type: Mapped[str] = mapped_column(String(30), default="document")  # pdf|docx|pptx|image|video|link
    external_url: Mapped[str] = mapped_column(String(500), default="")
    document_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("uploaded_documents.id", ondelete="SET NULL"), nullable=True)
    description: Mapped[str] = mapped_column(Text, default="")


class Assignment(Base, TimestampMixin):
    __tablename__ = "assignments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    classroom_id: Mapped[str] = mapped_column(String(36), ForeignKey("classrooms.id", ondelete="CASCADE"), index=True)
    created_by_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    assignment_type: Mapped[str] = mapped_column(String(40), default="written")  # written|coding|project|research|quiz|practical
    max_marks: Mapped[float] = mapped_column(Float, default=100.0)
    due_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AssignmentSubmission(Base, TimestampMixin):
    __tablename__ = "assignment_submissions"
    __table_args__ = (UniqueConstraint("assignment_id", "student_id", name="uq_assignment_student"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    assignment_id: Mapped[str] = mapped_column(String(36), ForeignKey("assignments.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    content: Mapped[str] = mapped_column(Text, default="")
    document_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    marks_awarded: Mapped[float | None] = mapped_column(Float, nullable=True)
    feedback: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(30), default="submitted")  # submitted|graded|returned
    graded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Examination(Base, TimestampMixin):
    __tablename__ = "examinations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    classroom_id: Mapped[str] = mapped_column(String(36), ForeignKey("classrooms.id", ondelete="CASCADE"), index=True)
    created_by_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    subject: Mapped[str] = mapped_column(String(120), default="")
    topic: Mapped[str] = mapped_column(String(150), default="")
    instructions: Mapped[str] = mapped_column(Text, default="")
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_minutes: Mapped[int] = mapped_column(Integer, default=60)
    total_marks: Mapped[float] = mapped_column(Float, default=100.0)
    passing_marks: Mapped[float] = mapped_column(Float, default=40.0)
    negative_marking: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(30), default="published")  # draft|published|closed
    domain_code: Mapped[str] = mapped_column(String(60), default="general")
    difficulty_level: Mapped[str] = mapped_column(String(30), default="mixed")
    results_published: Mapped[bool] = mapped_column(Boolean, default=True)
    show_explanations: Mapped[bool] = mapped_column(Boolean, default=True)
    proctoring_config: Mapped[dict] = mapped_column(
        JSON,
        default=lambda: {
            "camera_optional": True,
            "require_camera": False,
            "mic_optional": False,
            "block_copy_paste": True,
            "strict_mode": True,
        },
    )
    integrity_config: Mapped[dict] = mapped_column(
        JSON,
        default=lambda: {
            "fullscreen": True,
            "tab_visibility": True,
            "randomize": True,
            "max_violations": 3,
            "auto_submit_on_limit": False,
        },
    )
    questions: Mapped[list] = mapped_column(JSON, default=list)


class QuestionBankItem(Base, TimestampMixin):
    __tablename__ = "question_bank_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    owner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    institution_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    domain_code: Mapped[str] = mapped_column(String(60), default="general", index=True)
    subject: Mapped[str] = mapped_column(String(120), default="", index=True)
    topic: Mapped[str] = mapped_column(String(150), default="", index=True)
    learning_outcome: Mapped[str] = mapped_column(String(250), default="")
    difficulty: Mapped[str] = mapped_column(String(20), default="medium")  # easy|medium|hard
    question_type: Mapped[str] = mapped_column(
        String(30), default="mcq"
    )  # mcq|multi_select|true_false|short_answer|long_answer|numerical|coding|case_study
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    options: Mapped[list] = mapped_column(JSON, default=list)
    correct_answer: Mapped[object] = mapped_column(JSON, default=0)
    explanation: Mapped[str] = mapped_column(Text, default="")
    marks: Mapped[float] = mapped_column(Float, default=1.0)
    source: Mapped[str] = mapped_column(String(30), default="teacher")  # teacher|ai_generated|imported
    approved: Mapped[bool] = mapped_column(Boolean, default=True)


class ExamAttempt(Base, TimestampMixin):
    __tablename__ = "exam_attempts"
    __table_args__ = (UniqueConstraint("exam_id", "student_id", name="uq_exam_student_attempt"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    exam_id: Mapped[str] = mapped_column(String(36), ForeignKey("examinations.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acknowledged_integrity: Mapped[bool] = mapped_column(Boolean, default=True)
    question_order: Mapped[list] = mapped_column(JSON, default=list)
    answers: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(30), default="in_progress")  # in_progress|submitted|auto_submitted|flagged
    visited_ids: Mapped[list] = mapped_column(JSON, default=list)
    marked_for_review_ids: Mapped[list] = mapped_column(JSON, default=list)
    question_times: Mapped[dict] = mapped_column(JSON, default=dict)
    current_question_index: Mapped[int] = mapped_column(Integer, default=0)
    refresh_count: Mapped[int] = mapped_column(Integer, default=0)
    camera_consented: Mapped[bool] = mapped_column(Boolean, default=False)
    manual_scores: Mapped[dict] = mapped_column(JSON, default=dict)
    teacher_feedback: Mapped[str] = mapped_column(Text, default="")
    ai_analysis: Mapped[dict] = mapped_column(JSON, default=dict)
    violation_count: Mapped[int] = mapped_column(Integer, default=0)
    score: Mapped[float] = mapped_column(Float, default=0.0)
    percentage: Mapped[float] = mapped_column(Float, default=0.0)
    correct_count: Mapped[int] = mapped_column(Integer, default=0)
    incorrect_count: Mapped[int] = mapped_column(Integer, default=0)
    unanswered_count: Mapped[int] = mapped_column(Integer, default=0)
    analytics: Mapped[dict] = mapped_column(JSON, default=dict)


class ExamIntegrityEvent(Base):
    __tablename__ = "exam_integrity_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    exam_id: Mapped[str] = mapped_column(String(36), ForeignKey("examinations.id", ondelete="CASCADE"), index=True)
    attempt_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    student_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    event_type: Mapped[str] = mapped_column(String(60), nullable=False)  # tab_hidden|fullscreen_exit|window_blur|copy_attempt|paste_attempt|camera_disconnected|multiple_faces|no_face|refresh|reconnected|submitted
    severity: Mapped[str] = mapped_column(String(20), default="warning")  # info|warning|critical
    details: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CbtSelfExam(Base, TimestampMixin):
    __tablename__ = "cbt_self_exams"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    student_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    domain_code: Mapped[str] = mapped_column(String(60), default="general", index=True)
    subject: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    topics: Mapped[list] = mapped_column(JSON, default=list)
    difficulty: Mapped[str] = mapped_column(String(30), default="moderate_to_difficult")
    exam_format: Mapped[str] = mapped_column(String(40), default="mixed")
    mode_label: Mapped[str] = mapped_column(String(40), default="standard")  # quick|practice|standard|advanced|comprehensive|custom
    duration_minutes: Mapped[int] = mapped_column(Integer, default=60)
    total_marks: Mapped[float] = mapped_column(Float, default=50.0)
    negative_marking: Mapped[float] = mapped_column(Float, default=0.0)
    instructions: Mapped[str] = mapped_column(Text, default="")
    question_source: Mapped[str] = mapped_column(String(40), default="verified_bank")  # ai_generated|verified_bank|hybrid
    ai_provider: Mapped[str] = mapped_column(String(40), default="")
    ai_model: Mapped[str] = mapped_column(String(100), default="")
    source_note: Mapped[str] = mapped_column(Text, default="")
    security_mode: Mapped[str] = mapped_column(String(20), default="practice")  # practice|strict
    integrity_config: Mapped[dict] = mapped_column(JSON, default=dict)
    proctoring_config: Mapped[dict] = mapped_column(JSON, default=dict)
    questions: Mapped[list] = mapped_column(JSON, default=list)


class CbtSelfAttempt(Base, TimestampMixin):
    __tablename__ = "cbt_self_attempts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    self_exam_id: Mapped[str] = mapped_column(String(36), ForeignKey("cbt_self_exams.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acknowledged_integrity: Mapped[bool] = mapped_column(Boolean, default=True)
    question_order: Mapped[list] = mapped_column(JSON, default=list)
    answers: Mapped[dict] = mapped_column(JSON, default=dict)
    visited_ids: Mapped[list] = mapped_column(JSON, default=list)
    marked_for_review_ids: Mapped[list] = mapped_column(JSON, default=list)
    question_times: Mapped[dict] = mapped_column(JSON, default=dict)
    current_question_index: Mapped[int] = mapped_column(Integer, default=0)
    refresh_count: Mapped[int] = mapped_column(Integer, default=0)
    camera_consented: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(30), default="in_progress")  # in_progress|submitted|auto_submitted
    violation_count: Mapped[int] = mapped_column(Integer, default=0)
    score: Mapped[float] = mapped_column(Float, default=0.0)
    percentage: Mapped[float] = mapped_column(Float, default=0.0)
    correct_count: Mapped[int] = mapped_column(Integer, default=0)
    incorrect_count: Mapped[int] = mapped_column(Integer, default=0)
    unanswered_count: Mapped[int] = mapped_column(Integer, default=0)
    analytics: Mapped[dict] = mapped_column(JSON, default=dict)
    ai_analysis: Mapped[dict] = mapped_column(JSON, default=dict)


class CbtViolationLog(Base):
    __tablename__ = "cbt_violation_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    attempt_kind: Mapped[str] = mapped_column(String(20), nullable=False, index=True)  # teacher|self
    exam_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    attempt_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    student_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    event_type: Mapped[str] = mapped_column(String(60), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), default="warning")
    details: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class CbtTopicPerformance(Base, TimestampMixin):
    __tablename__ = "cbt_topic_performances"
    __table_args__ = (UniqueConstraint("student_id", "subject", "topic", name="uq_cbt_student_subj_topic"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    student_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    domain_code: Mapped[str] = mapped_column(String(60), default="general")
    subject: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    topic: Mapped[str] = mapped_column(String(150), nullable=False, index=True)
    attempts_count: Mapped[int] = mapped_column(Integer, default=0)
    correct_total: Mapped[int] = mapped_column(Integer, default=0)
    questions_total: Mapped[int] = mapped_column(Integer, default=0)
    accuracy_percent: Mapped[float] = mapped_column(Float, default=0.0)
    last_tested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# --- Portfolio & Resume ---
class PortfolioItem(Base, TimestampMixin):
    __tablename__ = "portfolio_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    student_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    item_type: Mapped[str] = mapped_column(String(40), nullable=False)  # project|certification|achievement|internship|competition|publication|volunteer|leadership
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    organization: Mapped[str] = mapped_column(String(180), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    highlights: Mapped[list] = mapped_column(JSON, default=list)
    skills: Mapped[list] = mapped_column(JSON, default=list)
    url: Mapped[str] = mapped_column(String(500), default="")
    start_date: Mapped[str] = mapped_column(String(20), default="")
    end_date: Mapped[str] = mapped_column(String(20), default="")
    provenance: Mapped[str] = mapped_column(String(40), default="self_reported")
    verification_status: Mapped[str] = mapped_column(String(30), default="unverified")


class Resume(Base, TimestampMixin):
    __tablename__ = "resumes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    student_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    template: Mapped[str] = mapped_column(String(40), default="ats_one_page")  # ats_one_page|technical|academic|internship|international
    summary: Mapped[str] = mapped_column(Text, default="")
    included_item_ids: Mapped[list] = mapped_column(JSON, default=list)
    snapshot_data: Mapped[dict] = mapped_column(JSON, default=dict)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# --- News & Opportunities ---
class NewsSource(Base, TimestampMixin):
    __tablename__ = "news_sources"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    feed_url: Mapped[str] = mapped_column(String(500), unique=True, nullable=False)
    category: Mapped[str] = mapped_column(String(60), default="general")
    domain_tags: Mapped[list] = mapped_column(JSON, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str] = mapped_column(Text, default="")


class NewsArticle(Base, TimestampMixin):
    __tablename__ = "news_articles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    source_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("news_sources.id", ondelete="SET NULL"), nullable=True)
    publisher: Mapped[str] = mapped_column(String(150), nullable=False)
    headline: Mapped[str] = mapped_column(String(350), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="")
    source_url: Mapped[str] = mapped_column(String(600), unique=True, nullable=False)
    category: Mapped[str] = mapped_column(String(60), default="general", index=True)
    domain_tags: Mapped[list] = mapped_column(JSON, default=list)
    why_it_matters: Mapped[str] = mapped_column(Text, default="")
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)


class NewsBookmark(Base, TimestampMixin):
    __tablename__ = "news_bookmarks"
    __table_args__ = (UniqueConstraint("user_id", "article_id", name="uq_user_news_bm"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    article_id: Mapped[str] = mapped_column(String(36), ForeignKey("news_articles.id", ondelete="CASCADE"), index=True)


class Opportunity(Base, TimestampMixin):
    __tablename__ = "opportunities"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    organization: Mapped[str] = mapped_column(String(180), nullable=False)
    opportunity_type: Mapped[str] = mapped_column(
        String(40), nullable=False, index=True
    )  # hackathon|scholarship|internship|competition|workshop|college_event|conference|research|exam|govt_recruitment|admission|fellowship|certification
    country: Mapped[str] = mapped_column(String(80), default="India")
    domain_tags: Mapped[list] = mapped_column(JSON, default=list)
    education_levels: Mapped[list] = mapped_column(JSON, default=list)
    description: Mapped[str] = mapped_column(Text, default="")
    eligibility: Mapped[str] = mapped_column(Text, default="")
    required_qualifications: Mapped[str] = mapped_column(Text, default="")
    benefits: Mapped[str] = mapped_column(Text, default="")
    fee_or_stipend: Mapped[str] = mapped_column(String(120), default="")
    location_or_mode: Mapped[str] = mapped_column(String(120), default="Online / Verify on official portal")
    application_deadline: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    event_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    deadline_note: Mapped[str] = mapped_column(String(200), default="Verify on official portal")
    is_recurring: Mapped[bool] = mapped_column(Boolean, default=False)
    official_url: Mapped[str] = mapped_column(String(500), nullable=False, unique=True)
    source_name: Mapped[str] = mapped_column(String(150), default="")
    source_type: Mapped[str] = mapped_column(
        String(30), default="official_portal"
    )  # official_portal|institution|teacher|verified_feed
    verification_status: Mapped[str] = mapped_column(
        String(30), default="verified_portal"
    )  # verified_portal|institution_published|teacher_published|pending_review|rejected
    status: Mapped[str] = mapped_column(String(30), default="active", index=True)  # active|archived|draft
    published_by_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    institution_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("institutions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    last_verified_date: Mapped[str] = mapped_column(String(30), default="")


class OpportunityBookmark(Base, TimestampMixin):
    __tablename__ = "opportunity_bookmarks"
    __table_args__ = (UniqueConstraint("user_id", "opportunity_id", name="uq_user_opp_bookmark"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    opportunity_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("opportunities.id", ondelete="CASCADE"), index=True
    )


class OpportunityApplication(Base, TimestampMixin):
    __tablename__ = "opportunity_applications"
    __table_args__ = (UniqueConstraint("user_id", "opportunity_id", name="uq_user_opp_application"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    opportunity_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("opportunities.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[str] = mapped_column(
        String(30), default="interested", index=True
    )  # interested|preparing|applied|shortlisted|accepted|rejected|withdrawn
    application_url: Mapped[str] = mapped_column(String(500), default="")
    application_ref: Mapped[str] = mapped_column(String(120), default="")
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    custom_deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    interview_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    next_step: Mapped[str] = mapped_column(String(250), default="")
    result_note: Mapped[str] = mapped_column(String(250), default="")
    reminder_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    reminder_days_before: Mapped[int] = mapped_column(Integer, default=3)
    reminder_schedule: Mapped[list] = mapped_column(JSON, default=lambda: [14, 7, 3, 1, 0])


class OpportunityStatusHistory(Base):
    __tablename__ = "opportunity_status_histories"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    application_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("opportunity_applications.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    opportunity_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("opportunities.id", ondelete="CASCADE"), index=True
    )
    old_status: Mapped[str] = mapped_column(String(30), default="")
    new_status: Mapped[str] = mapped_column(String(30), nullable=False)
    note: Mapped[str] = mapped_column(String(250), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class CalendarEvent(Base, TimestampMixin):
    __tablename__ = "calendar_events"
    __table_args__ = (UniqueConstraint("user_id", "opportunity_id", "event_type", name="uq_user_opp_cal_event"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    opportunity_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("opportunities.id", ondelete="CASCADE"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    event_type: Mapped[str] = mapped_column(
        String(40), default="deadline"
    )  # deadline|event|workshop|conference|exam|reminder|custom
    event_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    event_time: Mapped[str] = mapped_column(String(20), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    source_url: Mapped[str] = mapped_column(String(500), default="")
    synced_from_opportunity: Mapped[bool] = mapped_column(Boolean, default=False)


# --- ZENO Network ---
class Connection(Base, TimestampMixin):
    __tablename__ = "connections"
    __table_args__ = (UniqueConstraint("requester_id", "addressee_id", name="uq_connection_pair"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    requester_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    addressee_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|accepted|rejected|blocked
    note: Mapped[str] = mapped_column(String(300), default="")


class DirectMessage(Base):
    __tablename__ = "direct_messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    sender_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    recipient_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    document_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    attachment_name: Mapped[str] = mapped_column(String(255), default="")
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class Community(Base, TimestampMixin):
    __tablename__ = "communities"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(60), default="study")
    description: Mapped[str] = mapped_column(Text, default="")
    rules: Mapped[str] = mapped_column(Text, default="")
    tags: Mapped[list] = mapped_column(JSON, default=list)
    is_private: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class CommunityMember(Base):
    __tablename__ = "community_members"
    __table_args__ = (UniqueConstraint("community_id", "user_id", name="uq_community_member"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    community_id: Mapped[str] = mapped_column(String(36), ForeignKey("communities.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20), default="member")  # creator|admin|moderator|member
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CommunityPost(Base, TimestampMixin):
    __tablename__ = "community_posts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    community_id: Mapped[str] = mapped_column(String(36), ForeignKey("communities.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    post_type: Mapped[str] = mapped_column(String(40), default="discussion")  # discussion|project_collab|looking_for_teammates|achievement|event|question|poll|resource
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    skills_needed: Mapped[list] = mapped_column(JSON, default=list)
    poll_options: Mapped[list] = mapped_column(JSON, default=list)


class CommunityComment(Base, TimestampMixin):
    __tablename__ = "community_comments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    post_id: Mapped[str] = mapped_column(String(36), ForeignKey("community_posts.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    body: Mapped[str] = mapped_column(Text, nullable=False)


class CommunityPollVote(Base):
    __tablename__ = "community_poll_votes"
    __table_args__ = (UniqueConstraint("post_id", "user_id", name="uq_poll_user_vote"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    post_id: Mapped[str] = mapped_column(String(36), ForeignKey("community_posts.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    option_index: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ModerationReport(Base, TimestampMixin):
    __tablename__ = "moderation_reports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    reporter_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    target_type: Mapped[str] = mapped_column(String(40), nullable=False)  # user|post|message
    target_id: Mapped[str] = mapped_column(String(36), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="open")  # open|reviewed|resolved
