from __future__ import annotations

import json
import time

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import SessionLocal, get_db
from app.core.deps import get_current_user
from app.core.security import rate_limiter
from app.models.core_models import User
from app.models.ecosystem_models import (
    AIUsageLog,
    Conversation,
    ConversationMessage,
    UploadedDocument,
    UserMemory,
)
from app.services.document_service import save_and_extract_upload
from app.services.llm_gateway import (
    LLMUnavailableError,
    build_dynamic_system_prompt,
    get_provider_statuses,
    probe_provider_health,
    record_ai_usage,
    select_active_provider,
    stream_mentor_response,
)

router = APIRouter(prefix="/mentor", tags=["mentor"])
settings = get_settings()


class NewConvIn(BaseModel):
    title: str = "New conversation"


class RenameConvIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class SendMessageIn(BaseModel):
    content: str = Field(min_length=1, max_length=8000)


class FeedbackIn(BaseModel):
    feedback: int  # 1 or -1


class MemoryIn(BaseModel):
    category: str = "context"
    content: str = Field(min_length=3, max_length=500)


class MemoryPatchIn(BaseModel):
    content: str | None = None
    is_active: bool | None = None
    approved_by_user: bool | None = None


@router.get("/status")
def mentor_status():
    statuses = get_provider_statuses()
    available = any(p.configured for p in statuses)
    return {
        "available": available,
        "providers": [
            {
                "name": p.name,
                "model": p.model,
                "configured": p.configured,
                "note": p.note,
                "fallback_models": p.fallback_models or [],
            }
            for p in statuses
        ],
        "notice": (
            "Live LLM gateway configured. Use /mentor/health to verify active model availability."
            if available
            else "No LLM API key is configured. Set GEMINI_API_KEY, OPENAI_API_KEY, ANTHROPIC_API_KEY, or ZENO_LOCAL_LLM_BASE_URL in backend/.env. ZENO never fabricates AI responses."
        ),
    }


@router.get("/health")
async def mentor_health(user: User = Depends(get_current_user)):
    return await probe_provider_health()


@router.get("/usage")
def mentor_usage(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = (
        db.query(AIUsageLog)
        .filter_by(user_id=user.id)
        .order_by(AIUsageLog.created_at.desc())
        .limit(30)
        .all()
    )
    return {
        "total_requests": len(rows),
        "successful": sum(1 for r in rows if r.status == "ok"),
        "errors": sum(1 for r in rows if r.status == "error"),
        "recent": [
            {
                "feature": r.feature,
                "provider": r.provider,
                "model": r.model,
                "latency_ms": r.latency_ms,
                "status": r.status,
                "error_code": r.error_code,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows[:10]
        ],
    }


@router.get("/conversations")
def list_conversations(
    q: str = "",
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(Conversation)
        .filter_by(user_id=user.id)
        .order_by(Conversation.updated_at.desc())
        .all()
    )
    if q.strip():
        ql = q.lower().strip()
        rows = [c for c in rows if ql in c.title.lower()]
    return [
        {
            "id": c.id,
            "title": c.title,
            "attached_count": len(c.attached_document_ids or []),
            "updated_at": c.updated_at.isoformat(),
        }
        for c in rows
    ]


@router.post("/conversations", status_code=201)
def create_conversation(
    payload: NewConvIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    c = Conversation(user_id=user.id, title=payload.title.strip()[:200] or "New conversation")
    db.add(c)
    db.commit()
    db.refresh(c)
    return {"id": c.id, "title": c.title, "attachments": [], "messages": []}


@router.patch("/conversations/{conv_id}")
def rename_conversation(
    conv_id: str,
    payload: RenameConvIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    c = db.query(Conversation).filter_by(id=conv_id, user_id=user.id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    c.title = payload.title.strip()[:200]
    db.commit()
    return {"id": c.id, "title": c.title}


@router.get("/conversations/{conv_id}")
def get_conversation(
    conv_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    c = db.query(Conversation).filter_by(id=conv_id, user_id=user.id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    msgs = (
        db.query(ConversationMessage)
        .filter_by(conversation_id=c.id)
        .order_by(ConversationMessage.created_at.asc())
        .all()
    )
    docs = []
    if c.attached_document_ids:
        for d in (
            db.query(UploadedDocument)
            .filter(UploadedDocument.id.in_(c.attached_document_ids), UploadedDocument.owner_id == user.id)
            .all()
        ):
            docs.append({
                "id": d.id,
                "filename": d.original_filename,
                "extraction_status": d.extraction_status,
                "size_bytes": d.size_bytes,
            })
    return {
        "id": c.id,
        "title": c.title,
        "attachments": docs,
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "provider": m.provider,
                "model": m.model,
                "sources": m.sources or [],
                "feedback": m.feedback,
                "created_at": m.created_at.isoformat(),
            }
            for m in msgs
        ],
    }


@router.delete("/conversations/{conv_id}")
def delete_conversation(
    conv_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    c = db.query(Conversation).filter_by(id=conv_id, user_id=user.id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    db.delete(c)
    db.commit()
    return {"status": "deleted"}


@router.post("/conversations/{conv_id}/attachments", status_code=201)
async def attach_document(
    conv_id: str,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    c = db.query(Conversation).filter_by(id=conv_id, user_id=user.id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    info = await save_and_extract_upload(file)
    doc = UploadedDocument(
        owner_id=user.id,
        doc_type="mentor_attachment",
        verification_status="verified",
        **info,
    )
    db.add(doc)
    db.flush()
    ids = list(c.attached_document_ids or [])
    if doc.id not in ids:
        ids.append(doc.id)
    c.attached_document_ids = ids
    db.commit()
    return {
        "id": doc.id,
        "filename": doc.original_filename,
        "extraction_status": doc.extraction_status,
        "size_bytes": doc.size_bytes,
    }


@router.delete("/conversations/{conv_id}/attachments/{doc_id}")
def remove_attachment(
    conv_id: str,
    doc_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    c = db.query(Conversation).filter_by(id=conv_id, user_id=user.id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    c.attached_document_ids = [x for x in (c.attached_document_ids or []) if x != doc_id]
    db.commit()
    return {"status": "removed"}


def _build_streaming_response(conv_id: str, user_id: str, system_prompt: str, sources_used: list[str], history: list[dict]):
    async def event_stream():
        t0 = time.monotonic()
        chunks: list[str] = []
        used_provider = ""
        used_model = ""
        try:
            async for provider, model, token in stream_mentor_response(system_prompt, history):
                used_provider, used_model = provider, model
                chunks.append(token)
                yield f"data: {json.dumps({'type': 'token', 'text': token})}\n\n"
            full_text = "".join(chunks)
            save_db = SessionLocal()
            try:
                assistant_msg = ConversationMessage(
                    conversation_id=conv_id,
                    role="assistant",
                    content=full_text,
                    provider=used_provider,
                    model=used_model,
                    sources=sources_used,
                )
                save_db.add(assistant_msg)
                save_db.commit()
                save_db.refresh(assistant_msg)
                record_ai_usage(
                    save_db,
                    user_id=user_id,
                    feature="mentor",
                    provider=used_provider,
                    model=used_model,
                    prompt_chars=len(system_prompt) + sum(len(m["content"]) for m in history),
                    completion_chars=len(full_text),
                    latency_ms=int((time.monotonic() - t0) * 1000),
                    status="ok",
                )
                yield f"data: {json.dumps({'type': 'done', 'message_id': assistant_msg.id, 'provider': used_provider, 'model': used_model, 'sources': sources_used})}\n\n"
            finally:
                save_db.close()
        except LLMUnavailableError as exc:
            err_db = SessionLocal()
            try:
                record_ai_usage(
                    err_db,
                    user_id=user_id,
                    feature="mentor",
                    provider=used_provider,
                    model=used_model,
                    latency_ms=int((time.monotonic() - t0) * 1000),
                    status="error",
                    error_code=exc.error_code,
                )
            finally:
                err_db.close()
            yield f"data: {json.dumps({'type': 'error', 'error_code': exc.error_code, 'detail': str(exc)})}\n\n"
        except Exception as exc:
            yield f"data: {json.dumps({'type': 'error', 'error_code': 'stream_error', 'detail': str(exc)})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.post("/conversations/{conv_id}/messages")
async def send_message(
    conv_id: str,
    payload: SendMessageIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rate_limiter.check(f"ai:{user.id}", settings.rate_limit_ai_per_min)
    c = db.query(Conversation).filter_by(id=conv_id, user_id=user.id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Conversation not found.")

    try:
        select_active_provider()
    except LLMUnavailableError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    user_msg = ConversationMessage(
        conversation_id=c.id, role="user", content=payload.content.strip()
    )
    db.add(user_msg)
    if c.title == "New conversation":
        c.title = payload.content.strip()[:72]
    db.commit()

    history_rows = (
        db.query(ConversationMessage)
        .filter_by(conversation_id=c.id)
        .order_by(ConversationMessage.created_at.desc())
        .limit(12)
        .all()
    )
    history = [{"role": m.role, "content": m.content} for m in reversed(history_rows) if m.role in {"user", "assistant"}]
    system_prompt, sources_used = build_dynamic_system_prompt(db, user, payload.content, conversation=c)
    return _build_streaming_response(c.id, user.id, system_prompt, sources_used, history)


@router.post("/conversations/{conv_id}/regenerate")
async def regenerate_last_response(
    conv_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rate_limiter.check(f"ai:{user.id}", settings.rate_limit_ai_per_min)
    c = db.query(Conversation).filter_by(id=conv_id, user_id=user.id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    try:
        select_active_provider()
    except LLMUnavailableError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    msgs = (
        db.query(ConversationMessage)
        .filter_by(conversation_id=c.id)
        .order_by(ConversationMessage.created_at.asc())
        .all()
    )
    if not msgs:
        raise HTTPException(status_code=400, detail="No messages to regenerate.")
    if msgs[-1].role == "assistant":
        db.delete(msgs[-1])
        db.commit()
        msgs = msgs[:-1]
    if not msgs or msgs[-1].role != "user":
        raise HTTPException(status_code=400, detail="No user message found to regenerate from.")
    history = [{"role": m.role, "content": m.content} for m in msgs[-12:] if m.role in {"user", "assistant"}]
    system_prompt, sources_used = build_dynamic_system_prompt(db, user, msgs[-1].content, conversation=c)
    return _build_streaming_response(c.id, user.id, system_prompt, sources_used, history)


@router.post("/messages/{msg_id}/feedback")
def message_feedback(
    msg_id: str,
    payload: FeedbackIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.feedback not in {-1, 1}:
        raise HTTPException(status_code=400, detail="Feedback must be 1 or -1.")
    m = (
        db.query(ConversationMessage)
        .join(Conversation, Conversation.id == ConversationMessage.conversation_id)
        .filter(ConversationMessage.id == msg_id, Conversation.user_id == user.id)
        .first()
    )
    if not m:
        raise HTTPException(status_code=404, detail="Message not found.")
    m.feedback = payload.feedback
    db.commit()
    return {"id": m.id, "feedback": m.feedback}


@router.get("/memories")
def list_memories(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(UserMemory).filter_by(user_id=user.id).order_by(UserMemory.updated_at.desc()).all()
    return [
        {
            "id": m.id,
            "category": m.category,
            "content": m.content,
            "source": m.source,
            "approved_by_user": m.approved_by_user,
            "is_active": m.is_active,
        }
        for m in rows
    ]


@router.post("/memories", status_code=201)
def create_memory(
    payload: MemoryIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = UserMemory(
        user_id=user.id,
        category=payload.category,
        content=payload.content.strip(),
        source="user_explicit",
        approved_by_user=True,
        is_active=True,
    )
    db.add(m)
    db.commit()
    db.refresh(m)
    return {"id": m.id, "category": m.category, "content": m.content, "source": m.source, "is_active": m.is_active}


@router.patch("/memories/{mem_id}")
def patch_memory(
    mem_id: str,
    payload: MemoryPatchIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = db.query(UserMemory).filter_by(id=mem_id, user_id=user.id).first()
    if not m:
        raise HTTPException(status_code=404, detail="Memory not found.")
    if payload.content is not None:
        m.content = payload.content.strip()
    if payload.is_active is not None:
        m.is_active = payload.is_active
    if payload.approved_by_user is not None:
        m.approved_by_user = payload.approved_by_user
    db.commit()
    return {"id": m.id, "content": m.content, "is_active": m.is_active, "approved_by_user": m.approved_by_user}


@router.delete("/memories/{mem_id}")
def delete_memory(
    mem_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = db.query(UserMemory).filter_by(id=mem_id, user_id=user.id).first()
    if not m:
        raise HTTPException(status_code=404, detail="Memory not found.")
    db.delete(m)
    db.commit()
    return {"status": "deleted"}
