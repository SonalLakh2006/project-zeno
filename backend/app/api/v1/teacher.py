from __future__ import annotations

import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.audit import log_audit
from app.core.database import get_db
from app.core.deps import get_current_user, require_role
from app.models.core_models import Notification, User
from app.models.ecosystem_models import (
    AcademicRecord,
    Assignment,
    AssignmentSubmission,
    Classroom,
    ClassroomEnrollment,
    ExamIntegrityEvent,
    Examination,
    LearningMaterial,
    UploadedDocument,
)
from app.services.document_service import save_and_extract_upload

router = APIRouter(prefix="/teacher", tags=["teacher"])


class ClassroomIn(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    subject: str = Field(min_length=2, max_length=120)
    grade_or_semester: str = ""
    description: str = ""


class JoinClassroomIn(BaseModel):
    invite_code: str


class AssignmentIn(BaseModel):
    title: str
    description: str = ""
    assignment_type: str = "written"
    max_marks: float = Field(default=100.0, gt=0, le=1000)
    due_date: datetime | None = None


class SubmissionIn(BaseModel):
    content: str = Field(min_length=1)


class GradeIn(BaseModel):
    marks_awarded: float = Field(ge=0)
    feedback: str = ""


class ExamIn(BaseModel):
    title: str
    subject: str = ""
    scheduled_at: datetime | None = None
    duration_minutes: int = Field(default=60, ge=5, le=300)
    total_marks: float = Field(default=100.0, gt=0)
    questions: list = []


class IntegrityEventIn(BaseModel):
    event_type: str  # tab_hidden|fullscreen_exit|window_blur
    details: str = ""


def _assert_teacher_owns_class(db: Session, teacher: User, classroom_id: str) -> Classroom:
    c = db.query(Classroom).filter_by(id=classroom_id, teacher_id=teacher.id).first()
    if not c:
        raise HTTPException(status_code=403, detail="Classroom not found or not assigned to you.")
    return c


@router.get("/dashboard")
def teacher_dashboard(user: User = Depends(require_role("teacher")), db: Session = Depends(get_db)):
    classes = db.query(Classroom).filter_by(teacher_id=user.id).all()
    class_ids = [c.id for c in classes]
    total_students = db.query(ClassroomEnrollment).filter(ClassroomEnrollment.classroom_id.in_(class_ids)).count() if class_ids else 0
    assignments = db.query(Assignment).filter(Assignment.classroom_id.in_(class_ids)).all() if class_ids else []
    assignment_ids = [a.id for a in assignments]
    pending_grading = db.query(AssignmentSubmission).filter(AssignmentSubmission.assignment_id.in_(assignment_ids), AssignmentSubmission.status == "submitted").count() if assignment_ids else 0
    exams = db.query(Examination).filter(Examination.classroom_id.in_(class_ids)).order_by(Examination.scheduled_at.asc()).limit(5).all() if class_ids else []
    materials_count = db.query(LearningMaterial).filter(LearningMaterial.classroom_id.in_(class_ids)).count() if class_ids else 0

    return {
        "classrooms_count": len(classes),
        "total_students": total_students,
        "pending_evaluations": pending_grading,
        "materials_count": materials_count,
        "upcoming_exams": [
            {"id": e.id, "title": e.title, "subject": e.subject, "scheduled_at": e.scheduled_at.isoformat() if e.scheduled_at else None}
            for e in exams
        ],
        "classrooms": [
            {
                "id": c.id,
                "name": c.name,
                "subject": c.subject,
                "grade_or_semester": c.grade_or_semester,
                "invite_code": c.invite_code,
                "student_count": db.query(ClassroomEnrollment).filter_by(classroom_id=c.id).count(),
            }
            for c in classes
        ],
    }


@router.get("/classrooms")
def list_classrooms(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role == "teacher":
        rows = db.query(Classroom).filter_by(teacher_id=user.id).all()
    elif user.role == "student":
        rows = (
            db.query(Classroom)
            .join(ClassroomEnrollment, ClassroomEnrollment.classroom_id == Classroom.id)
            .filter(ClassroomEnrollment.student_id == user.id)
            .all()
        )
    else:
        rows = db.query(Classroom).filter_by(institution_id=user.institution_id).all() if user.institution_id else []
    return [
        {
            "id": c.id,
            "name": c.name,
            "subject": c.subject,
            "grade_or_semester": c.grade_or_semester,
            "description": c.description,
            "invite_code": c.invite_code if user.role != "student" else "",
            "student_count": db.query(ClassroomEnrollment).filter_by(classroom_id=c.id).count(),
        }
        for c in rows
    ]


@router.post("/classrooms", status_code=201)
def create_classroom(payload: ClassroomIn, user: User = Depends(require_role("teacher")), db: Session = Depends(get_db)):
    code = f"ZN-{secrets.token_hex(3).upper()}"
    c = Classroom(
        institution_id=user.institution_id,
        teacher_id=user.id,
        invite_code=code,
        **payload.model_dump(),
    )
    db.add(c)
    db.commit()
    db.refresh(c)
    return {"id": c.id, "name": c.name, "subject": c.subject, "invite_code": c.invite_code}


@router.post("/classrooms/join")
def join_classroom(payload: JoinClassroomIn, user: User = Depends(require_role("student")), db: Session = Depends(get_db)):
    code = payload.invite_code.strip().upper()
    c = db.query(Classroom).filter_by(invite_code=code).first()
    if not c:
        raise HTTPException(status_code=404, detail="Invalid classroom invite code.")
    existing = db.query(ClassroomEnrollment).filter_by(classroom_id=c.id, student_id=user.id).first()
    if not existing:
        db.add(ClassroomEnrollment(classroom_id=c.id, student_id=user.id))
        db.commit()
    return {"classroom_id": c.id, "name": c.name, "subject": c.subject}


@router.get("/classrooms/{classroom_id}")
def classroom_detail(classroom_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    c = db.get(Classroom, classroom_id)
    if not c:
        raise HTTPException(status_code=404, detail="Classroom not found.")
    if user.role == "teacher" and c.teacher_id != user.id:
        raise HTTPException(status_code=403, detail="Not authorized for this classroom.")
    if user.role == "student":
        if not db.query(ClassroomEnrollment).filter_by(classroom_id=c.id, student_id=user.id).first():
            raise HTTPException(status_code=403, detail="You are not enrolled in this classroom.")

    students = (
        db.query(User)
        .join(ClassroomEnrollment, ClassroomEnrollment.student_id == User.id)
        .filter(ClassroomEnrollment.classroom_id == c.id)
        .all()
    )
    materials = db.query(LearningMaterial).filter_by(classroom_id=c.id).order_by(LearningMaterial.created_at.desc()).all()
    assignments = db.query(Assignment).filter_by(classroom_id=c.id).order_by(Assignment.created_at.desc()).all()
    exams = db.query(Examination).filter_by(classroom_id=c.id).order_by(Examination.created_at.desc()).all()

    return {
        "id": c.id,
        "name": c.name,
        "subject": c.subject,
        "grade_or_semester": c.grade_or_semester,
        "invite_code": c.invite_code if user.role == "teacher" else "",
        "students": [{"id": s.id, "full_name": s.full_name, "email": s.email} for s in students] if user.role == "teacher" else [],
        "materials": [
            {
                "id": m.id,
                "title": m.title,
                "subject": m.subject,
                "unit": m.unit,
                "topic": m.topic,
                "material_type": m.material_type,
                "external_url": m.external_url,
                "document_id": m.document_id,
                "description": m.description,
            }
            for m in materials
        ],
        "assignments": [
            {
                "id": a.id,
                "title": a.title,
                "description": a.description,
                "assignment_type": a.assignment_type,
                "max_marks": a.max_marks,
                "due_date": a.due_date.isoformat() if a.due_date else None,
                "submission_count": db.query(AssignmentSubmission).filter_by(assignment_id=a.id).count(),
            }
            for a in assignments
        ],
        "exams": [
            {
                "id": e.id,
                "title": e.title,
                "subject": e.subject,
                "duration_minutes": e.duration_minutes,
                "total_marks": e.total_marks,
                "scheduled_at": e.scheduled_at.isoformat() if e.scheduled_at else None,
                "integrity_config": e.integrity_config,
                "integrity_notice": "Browser fullscreen & tab-visibility logs provide basic telemetry only, not cheat-proof proctoring.",
            }
            for e in exams
        ],
    }


@router.post("/classrooms/{classroom_id}/materials", status_code=201)
async def upload_material(
    classroom_id: str,
    title: str = Form(...),
    unit: str = Form(""),
    topic: str = Form(""),
    material_type: str = Form("pdf"),
    external_url: str = Form(""),
    description: str = Form(""),
    file: UploadFile | None = File(None),
    user: User = Depends(require_role("teacher")),
    db: Session = Depends(get_db),
):
    c = _assert_teacher_owns_class(db, user, classroom_id)
    doc_id = None
    if file is not None and file.filename:
        info = await save_and_extract_upload(file)
        doc = UploadedDocument(owner_id=user.id, doc_type="material", verification_status="verified", **info)
        db.add(doc)
        db.flush()
        doc_id = doc.id

    m = LearningMaterial(
        classroom_id=c.id,
        uploaded_by_id=user.id,
        title=title.strip(),
        subject=c.subject,
        unit=unit.strip(),
        topic=topic.strip(),
        material_type=material_type,
        external_url=external_url.strip(),
        document_id=doc_id,
        description=description.strip(),
    )
    db.add(m)

    # Notify enrolled students
    for enr in db.query(ClassroomEnrollment).filter_by(classroom_id=c.id).all():
        db.add(
            Notification(
                user_id=enr.student_id,
                category="material",
                title=f"New material in {c.name}",
                body=f"{m.title} ({m.subject})",
                link_url="/academics",
            )
        )
    db.commit()
    db.refresh(m)
    return {"id": m.id, "title": m.title, "document_id": m.document_id}


@router.post("/classrooms/{classroom_id}/assignments", status_code=201)
def create_assignment(
    classroom_id: str,
    payload: AssignmentIn,
    user: User = Depends(require_role("teacher")),
    db: Session = Depends(get_db),
):
    c = _assert_teacher_owns_class(db, user, classroom_id)
    a = Assignment(classroom_id=c.id, created_by_id=user.id, **payload.model_dump())
    db.add(a)
    db.commit()
    db.refresh(a)
    return {"id": a.id, "title": a.title, "max_marks": a.max_marks}


@router.post("/assignments/{assignment_id}/submit", status_code=201)
def submit_assignment(
    assignment_id: str,
    payload: SubmissionIn,
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    a = db.get(Assignment, assignment_id)
    if not a:
        raise HTTPException(status_code=404, detail="Assignment not found.")
    if not db.query(ClassroomEnrollment).filter_by(classroom_id=a.classroom_id, student_id=user.id).first():
        raise HTTPException(status_code=403, detail="You are not enrolled in this classroom.")
    existing = db.query(AssignmentSubmission).filter_by(assignment_id=a.id, student_id=user.id).first()
    if existing:
        existing.content = payload.content
        existing.status = "submitted"
        db.commit()
        return {"id": existing.id, "status": existing.status}
    sub = AssignmentSubmission(assignment_id=a.id, student_id=user.id, content=payload.content, status="submitted")
    db.add(sub)
    db.commit()
    db.refresh(sub)
    return {"id": sub.id, "status": sub.status}


@router.get("/assignments/{assignment_id}/submissions")
def list_submissions(
    assignment_id: str,
    user: User = Depends(require_role("teacher")),
    db: Session = Depends(get_db),
):
    a = db.get(Assignment, assignment_id)
    if not a:
        raise HTTPException(status_code=404, detail="Assignment not found.")
    _assert_teacher_owns_class(db, user, a.classroom_id)
    subs = db.query(AssignmentSubmission).filter_by(assignment_id=a.id).all()
    out = []
    for s in subs:
        st = db.get(User, s.student_id)
        out.append({
            "id": s.id,
            "student_id": s.student_id,
            "student_name": st.full_name if st else "Student",
            "content": s.content,
            "marks_awarded": s.marks_awarded,
            "feedback": s.feedback,
            "status": s.status,
        })
    return out


@router.post("/submissions/{submission_id}/grade")
def grade_submission(
    submission_id: str,
    payload: GradeIn,
    user: User = Depends(require_role("teacher")),
    db: Session = Depends(get_db),
):
    sub = db.get(AssignmentSubmission, submission_id)
    if not sub:
        raise HTTPException(status_code=404, detail="Submission not found.")
    a = db.get(Assignment, sub.assignment_id)
    c = _assert_teacher_owns_class(db, user, a.classroom_id)
    if payload.marks_awarded > a.max_marks:
        raise HTTPException(status_code=400, detail=f"Marks cannot exceed max marks ({a.max_marks}).")
    sub.marks_awarded = payload.marks_awarded
    sub.feedback = payload.feedback
    sub.status = "graded"
    sub.graded_at = datetime.now(timezone.utc)

    # Record verified teacher-submitted academic mark (student cannot tamper!)
    db.add(
        AcademicRecord(
            student_id=sub.student_id,
            institution_id=c.institution_id,
            subject_name=c.subject,
            record_type="assignment",
            title=a.title,
            score=payload.marks_awarded,
            max_score=a.max_marks,
            provenance="teacher_submitted",
            verification_status="verified",
            submitted_by_id=user.id,
            notes=payload.feedback,
        )
    )
    db.add(
        Notification(
            user_id=sub.student_id,
            category="assessment",
            title=f"Assignment graded: {a.title}",
            body=f"Score: {payload.marks_awarded}/{a.max_marks}",
            link_url="/academics",
        )
    )
    db.commit()
    log_audit(db, actor_id=user.id, actor_role=user.role, action="submission.grade", target_type="submission", target_id=sub.id, details={"marks": payload.marks_awarded})
    return {"id": sub.id, "status": sub.status, "marks_awarded": sub.marks_awarded, "provenance": "teacher_submitted"}


@router.post("/classrooms/{classroom_id}/exams", status_code=201)
def create_exam(
    classroom_id: str,
    payload: ExamIn,
    user: User = Depends(require_role("teacher")),
    db: Session = Depends(get_db),
):
    c = _assert_teacher_owns_class(db, user, classroom_id)
    e = Examination(classroom_id=c.id, created_by_id=user.id, subject=payload.subject or c.subject, **payload.model_dump(exclude={"subject"}))
    db.add(e)
    db.commit()
    db.refresh(e)
    return {"id": e.id, "title": e.title, "duration_minutes": e.duration_minutes}


@router.post("/exams/{exam_id}/integrity-event", status_code=201)
def log_exam_integrity(
    exam_id: str,
    payload: IntegrityEventIn,
    user: User = Depends(require_role("student")),
    db: Session = Depends(get_db),
):
    e = db.get(Examination, exam_id)
    if not e:
        raise HTTPException(status_code=404, detail="Examination not found.")
    ev = ExamIntegrityEvent(exam_id=e.id, student_id=user.id, event_type=payload.event_type, details=payload.details)
    db.add(ev)
    db.commit()
    return {"id": ev.id, "note": "Logged as basic browser telemetry (not cheat-proof proctoring)."}


@router.get("/classrooms/{classroom_id}/analytics")
def classroom_analytics(
    classroom_id: str,
    user: User = Depends(require_role("teacher")),
    db: Session = Depends(get_db),
):
    c = _assert_teacher_owns_class(db, user, classroom_id)
    student_count = db.query(ClassroomEnrollment).filter_by(classroom_id=c.id).count()
    assignments = db.query(Assignment).filter_by(classroom_id=c.id).all()
    a_ids = [a.id for a in assignments]
    graded = db.query(AssignmentSubmission).filter(AssignmentSubmission.assignment_id.in_(a_ids), AssignmentSubmission.status == "graded").all() if a_ids else []
    avg_pct = 0.0
    if graded:
        pcts = []
        a_map = {a.id: a.max_marks for a in assignments}
        for g in graded:
            mx = a_map.get(g.assignment_id, 100.0) or 100.0
            pcts.append((g.marks_awarded or 0.0) / mx * 100.0)
        avg_pct = round(sum(pcts) / len(pcts), 1)
    return {
        "classroom_id": c.id,
        "student_count": student_count,
        "assignments_count": len(assignments),
        "graded_submissions": len(graded),
        "average_score_percent": avg_pct,
    }
