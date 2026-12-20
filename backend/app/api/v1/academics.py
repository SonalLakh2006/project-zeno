from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.audit import log_audit
from app.core.database import get_db
from app.core.deps import assert_can_view_student_records, get_current_user, require_role
from app.models.core_models import EducationHistory, User
from app.models.ecosystem_models import AcademicRecord, AcademicSubject, UploadedDocument
from app.services.document_service import save_and_extract_upload

router = APIRouter(prefix="/academics", tags=["academics"])


class SubjectIn(BaseModel):
    name: str
    code: str = ""
    semester_or_class: str = ""
    syllabus_summary: str = ""
    exam_date: date | None = None
    target_score: str = ""


class RecordIn(BaseModel):
    subject_name: str
    record_type: str = "exam_mark"
    title: str
    score: float | None = None
    max_score: float | None = None
    recorded_date: date | None = None
    notes: str = ""


class VerifyDocIn(BaseModel):
    subject_name: str = ""
    title: str = ""
    score: float | None = None
    max_score: float | None = None
    approve: bool = True


class EduHistoryIn(BaseModel):
    institution_name: str
    degree_or_level: str
    field_of_study: str = ""
    board_or_university: str = ""
    start_year: str = ""
    end_year: str = ""
    grade_or_score: str = ""


@router.get("/subjects")
def list_subjects(user: User = Depends(require_role("student")), db: Session = Depends(get_db)):
    rows = db.query(AcademicSubject).filter_by(student_id=user.id).order_by(AcademicSubject.created_at.desc()).all()
    return [
        {
            "id": s.id,
            "name": s.name,
            "code": s.code,
            "semester_or_class": s.semester_or_class,
            "syllabus_summary": s.syllabus_summary,
            "exam_date": s.exam_date.isoformat() if s.exam_date else None,
            "target_score": s.target_score,
        }
        for s in rows
    ]


@router.post("/subjects", status_code=201)
def create_subject(payload: SubjectIn, user: User = Depends(require_role("student")), db: Session = Depends(get_db)):
    s = AcademicSubject(student_id=user.id, **payload.model_dump())
    db.add(s)
    db.commit()
    db.refresh(s)
    return {"id": s.id, "name": s.name, "exam_date": s.exam_date.isoformat() if s.exam_date else None}


@router.delete("/subjects/{subj_id}")
def delete_subject(subj_id: str, user: User = Depends(require_role("student")), db: Session = Depends(get_db)):
    s = db.query(AcademicSubject).filter_by(id=subj_id, student_id=user.id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Subject not found.")
    db.delete(s)
    db.commit()
    return {"status": "deleted"}


@router.get("/records")
def my_records(user: User = Depends(require_role("student")), db: Session = Depends(get_db)):
    rows = db.query(AcademicRecord).filter_by(student_id=user.id).order_by(AcademicRecord.created_at.desc()).all()
    return [
        {
            "id": r.id,
            "subject_name": r.subject_name,
            "record_type": r.record_type,
            "title": r.title,
            "score": r.score,
            "max_score": r.max_score,
            "recorded_date": r.recorded_date.isoformat() if r.recorded_date else None,
            "notes": r.notes,
            "provenance": r.provenance,
            "verification_status": r.verification_status,
        }
        for r in rows
    ]


@router.post("/records", status_code=201)
def add_self_record(payload: RecordIn, user: User = Depends(require_role("student")), db: Session = Depends(get_db)):
    r = AcademicRecord(
        student_id=user.id,
        institution_id=user.institution_id,
        provenance="self_reported",
        verification_status="verified",
        submitted_by_id=user.id,
        **payload.model_dump(),
    )
    db.add(r)
    db.commit()
    db.refresh(r)
    return {"id": r.id, "provenance": r.provenance, "title": r.title}


@router.delete("/records/{record_id}")
def delete_record(record_id: str, user: User = Depends(require_role("student")), db: Session = Depends(get_db)):
    r = db.query(AcademicRecord).filter_by(id=record_id, student_id=user.id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Record not found.")
    # Students must NEVER modify or delete teacher/institution-verified records!
    if r.provenance in {"teacher_submitted", "institution_verified", "officially_verified"}:
        raise HTTPException(status_code=403, detail="Verified institutional or teacher records cannot be modified by students.")
    db.delete(r)
    db.commit()
    return {"status": "deleted"}


@router.get("/students/{student_id}/records")
def view_student_records(
    student_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    assert_can_view_student_records(db, user, student_id, request)
    rows = db.query(AcademicRecord).filter_by(student_id=student_id).order_by(AcademicRecord.created_at.desc()).all()
    return [
        {
            "id": r.id,
            "subject_name": r.subject_name,
            "record_type": r.record_type,
            "title": r.title,
            "score": r.score,
            "max_score": r.max_score,
            "provenance": r.provenance,
            "verification_status": r.verification_status,
        }
        for r in rows
    ]


@router.get("/history")
def list_edu_history(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(EducationHistory).filter_by(user_id=user.id).order_by(EducationHistory.created_at.desc()).all()
    return [
        {
            "id": e.id,
            "institution_name": e.institution_name,
            "degree_or_level": e.degree_or_level,
            "field_of_study": e.field_of_study,
            "board_or_university": e.board_or_university,
            "start_year": e.start_year,
            "end_year": e.end_year,
            "grade_or_score": e.grade_or_score,
            "provenance": e.provenance,
        }
        for e in rows
    ]


@router.post("/history", status_code=201)
def add_edu_history(payload: EduHistoryIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    e = EducationHistory(user_id=user.id, provenance="self_reported", **payload.model_dump())
    db.add(e)
    db.commit()
    db.refresh(e)
    return {"id": e.id, "institution_name": e.institution_name}


@router.post("/documents/upload", status_code=201)
async def upload_document(
    doc_type: str = Form("marksheet"),
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    info = await save_and_extract_upload(file)
    doc = UploadedDocument(
        owner_id=user.id,
        doc_type=doc_type,
        verification_status="pending_verification",
        **info,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return {
        "id": doc.id,
        "doc_type": doc.doc_type,
        "original_filename": doc.original_filename,
        "size_bytes": doc.size_bytes,
        "sha256": doc.sha256,
        "extraction_status": doc.extraction_status,
        "extracted_preview": doc.extracted_text[:600],
        "extracted_fields": doc.extracted_fields or {},
        "verification_status": doc.verification_status,
    }


@router.get("/documents")
def list_documents(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(UploadedDocument).filter_by(owner_id=user.id).order_by(UploadedDocument.created_at.desc()).all()
    return [
        {
            "id": d.id,
            "doc_type": d.doc_type,
            "original_filename": d.original_filename,
            "size_bytes": d.size_bytes,
            "extraction_status": d.extraction_status,
            "extracted_fields": d.extracted_fields or {},
            "verification_status": d.verification_status,
            "created_at": d.created_at.isoformat(),
        }
        for d in rows
    ]


@router.post("/documents/{doc_id}/verify")
def verify_document(
    doc_id: str,
    payload: VerifyDocIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(UploadedDocument).filter_by(id=doc_id, owner_id=user.id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    doc.verification_status = "verified" if payload.approve else "rejected"
    created_record_id = None
    if payload.approve and doc.doc_type == "marksheet" and (payload.subject_name or payload.title):
        rec = AcademicRecord(
            student_id=user.id,
            institution_id=user.institution_id,
            subject_name=payload.subject_name or "Verified Marksheet",
            record_type="exam_mark",
            title=payload.title or doc.original_filename,
            score=payload.score,
            max_score=payload.max_score,
            provenance="self_reported",
            verification_status="verified",
            source_document_id=doc.id,
            submitted_by_id=user.id,
            notes="Extracted from uploaded document and confirmed by student (self-reported until institution verification).",
        )
        db.add(rec)
        db.flush()
        created_record_id = rec.id
    db.commit()
    log_audit(db, actor_id=user.id, actor_role=user.role, action="document.verify", target_type="document", target_id=doc.id, details={"approved": payload.approve})
    return {"id": doc.id, "verification_status": doc.verification_status, "academic_record_id": created_record_id}
