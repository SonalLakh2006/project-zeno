"""Intel (News & Opportunities), ZENO Network, Notifications, Admin, Parent & Privacy routers."""
from __future__ import annotations

import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.audit import log_audit
from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import bearer_scheme, extract_access_token, get_current_user, require_role
from app.core.security import decode_access_token, rate_limiter, revocation_store
from fastapi.security import HTTPAuthorizationCredentials
from app.models.career_models import Roadmap
from app.models.core_models import (
    AuditLog,
    Consent,
    Institution,
    Notification,
    ParentStudentLink,
    RefreshToken,
    StudentProfile,
    User,
)
from app.models.ecosystem_models import (
    AcademicRecord,
    Community,
    CommunityComment,
    CommunityMember,
    CommunityPollVote,
    CommunityPost,
    Connection,
    DirectMessage,
    ModerationReport,
    NewsArticle,
    NewsBookmark,
    NewsSource,
    Opportunity,
    PortfolioItem,
    UploadedDocument,
    UserMemory,
)
from app.services.document_service import save_and_extract_upload
from app.services.llm_gateway import LLMUnavailableError, generate_completion
from app.services.news_service import refresh_news_feeds

intel_router = APIRouter(prefix="/intel", tags=["intelligence"])
network_router = APIRouter(prefix="/network", tags=["network"])
notif_router = APIRouter(prefix="/notifications", tags=["notifications"])
admin_router = APIRouter(prefix="/admin", tags=["admin"])
parent_router = APIRouter(prefix="/parent", tags=["parent"])
privacy_router = APIRouter(prefix="/privacy", tags=["privacy"])


# --- NEWS & OPPORTUNITIES ---
@intel_router.get("/news")
def get_news(
    request: Request,
    category: str = "",
    q: str = "",
    bookmarked_only: bool = False,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
):
    current_user_id: str | None = None
    token, _source = extract_access_token(request, credentials)
    if token:
        try:
            current_user_id = decode_access_token(token)["sub"]
        except Exception:
            current_user_id = None

    query = db.query(NewsArticle)
    if category:
        query = query.filter(NewsArticle.category == category)
    if q.strip():
        like = f"%{q.strip()}%"
        query = query.filter(or_(NewsArticle.headline.ilike(like), NewsArticle.summary.ilike(like), NewsArticle.publisher.ilike(like)))
    bm_ids = (
        {b.article_id for b in db.query(NewsBookmark).filter_by(user_id=current_user_id).all()}
        if current_user_id
        else set()
    )
    rows = query.order_by(NewsArticle.published_at.desc()).limit(60).all()
    if bookmarked_only:
        rows = [a for a in rows if a.id in bm_ids]

    sources = db.query(NewsSource).all()
    any_error = any(bool(s.last_error) for s in sources)
    any_success = any(s.last_fetched_at is not None and not s.last_error for s in sources)
    if rows and any_success:
        status = "live"
    elif rows:
        status = "stale_cache"
    else:
        status = "unavailable"
    return {
        "source_status": status,
        "notice": (
            "Articles sourced directly from verified RSS publishers with original links and publication dates."
            if status == "live"
            else (
                "Live feeds are currently unreachable; displaying cached articles with their original timestamps."
                if status == "stale_cache"
                else "No live articles cached yet. Click Refresh Live Feeds to fetch from verified RSS publishers."
            )
        ),
        "has_feed_errors": any_error,
        "failed_sources": [s.name for s in sources if s.last_error],
        "categories": sorted({r[0] for r in db.query(NewsArticle.category).distinct().all() if r[0]}),
        "articles": [
            {
                "id": a.id,
                "publisher": a.publisher,
                "headline": a.headline,
                "summary": a.summary,
                "source_url": a.source_url,
                "category": a.category,
                "domain_tags": a.domain_tags or [],
                "why_it_matters": a.why_it_matters,
                "is_bookmarked": a.id in bm_ids,
                "published_at": a.published_at.isoformat() if a.published_at else None,
            }
            for a in rows
        ],
    }


@intel_router.post("/news/{article_id}/bookmark")
def bookmark_news(article_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not db.get(NewsArticle, article_id):
        raise HTTPException(status_code=404, detail="Article not found.")
    if not db.query(NewsBookmark).filter_by(user_id=user.id, article_id=article_id).first():
        db.add(NewsBookmark(user_id=user.id, article_id=article_id))
        db.commit()
    return {"bookmarked": True}


@intel_router.delete("/news/{article_id}/bookmark")
def unbookmark_news(article_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    bm = db.query(NewsBookmark).filter_by(user_id=user.id, article_id=article_id).first()
    if bm:
        db.delete(bm)
        db.commit()
    return {"bookmarked": False}


@intel_router.post("/news/{article_id}/explain")
async def explain_news_article(
    article_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rate_limiter.check(f"ai:{user.id}", get_settings().rate_limit_ai_per_min)
    a = db.get(NewsArticle, article_id)
    if not a:
        raise HTTPException(status_code=404, detail="Article not found.")
    profile = db.query(StudentProfile).filter_by(user_id=user.id).first() if user.role == "student" else None
    domain = (profile.domain_code if profile else user.role) or "general"
    sys_prompt = (
        "You are ZENO News Intelligence Analyst. Analyze the provided news item accurately without inventing facts "
        "not present or well-established. Respond in clear Markdown with concise sections: "
        "1. Simple Explanation, 2. Why It Matters, 3. Key Facts & Background, "
        f"4. Relevance for {domain.replace('_', ' ').title()} Students/Educators, "
        "5. Key Terms & Potential Exam Relevance."
    )
    user_prompt = (
        f"Publisher: {a.publisher}\nCategory: {a.category}\nHeadline: {a.headline}\n"
        f"Summary: {a.summary}\nOriginal URL: {a.source_url}\nPublished: {a.published_at}"
    )
    try:
        provider, model, explanation = await generate_completion(
            sys_prompt, user_prompt, db=db, user_id=user.id, feature="news_explain"
        )
        return {
            "article_id": a.id,
            "domain": domain,
            "provider": provider,
            "model": model,
            "explanation": explanation,
        }
    except LLMUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@intel_router.post("/news/refresh")
async def trigger_news_refresh(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return await refresh_news_feeds(db)


@intel_router.get("/opportunities")
def list_opportunities(opportunity_type: str = "", domain: str = "", db: Session = Depends(get_db)):
    q = db.query(Opportunity).filter(Opportunity.status == "active")
    if opportunity_type:
        q = q.filter(Opportunity.opportunity_type == opportunity_type)
    rows = q.order_by(Opportunity.title.asc()).all()
    if domain:
        rows = [o for o in rows if domain in (o.domain_tags or [])]
    return [
        {
            "id": o.id,
            "title": o.title,
            "organization": o.organization,
            "opportunity_type": o.opportunity_type,
            "country": o.country,
            "domain_tags": o.domain_tags or [],
            "education_levels": o.education_levels or [],
            "description": o.description or "",
            "eligibility": o.eligibility,
            "required_qualifications": o.required_qualifications,
            "benefits": o.benefits,
            "application_deadline": o.application_deadline.isoformat() if o.application_deadline else None,
            "event_date": o.event_date.isoformat() if o.event_date else None,
            "deadline_note": o.deadline_note,
            "official_url": o.official_url,
            "source_name": o.source_name,
            "source_type": o.source_type or "official_portal",
            "verification_status": o.verification_status or "verified_portal",
            "last_verified_date": o.last_verified_date,
        }
        for o in rows
    ]


# --- ZENO NETWORK ---
class ConnReqIn(BaseModel):
    addressee_id: str
    note: str = ""


class ConnActionIn(BaseModel):
    status: str  # accepted|rejected|blocked


class DirectMessageIn(BaseModel):
    recipient_id: str
    body: str = Field(min_length=1, max_length=2000)


class CommunityCreateIn(BaseModel):
    name: str = Field(min_length=3, max_length=150)
    category: str = "study"
    description: str = Field(min_length=5, max_length=1000)
    rules: str = ""
    tags: list[str] = []
    is_private: bool = False


class CommunityPostIn(BaseModel):
    post_type: str = "discussion"
    title: str = Field(min_length=3, max_length=220)
    body: str = Field(min_length=5, max_length=4000)
    skills_needed: list[str] = []
    poll_options: list[str] = []


class CommunityCommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=2000)


class PollVoteIn(BaseModel):
    option_index: int = Field(ge=0)


class ReportIn(BaseModel):
    target_type: str
    target_id: str
    reason: str = Field(min_length=5, max_length=1000)


@network_router.get("/directory")
def network_directory(
    q: str = "",
    domain: str = "",
    city: str = "",
    role: str = "",
    skill: str = "",
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows_q = db.query(User).filter(User.id != user.id, User.is_active == True, User.deleted_at == None)
    if role:
        rows_q = rows_q.filter(User.role == role)
    rows = rows_q.all()
    ql = q.lower().strip()
    city_l = city.lower().strip()
    skill_l = skill.lower().strip()
    out = []
    for u in rows:
        sp = db.query(StudentProfile).filter_by(user_id=u.id).first() if u.role == "student" else None
        # Minor protection: exclude private profiles from open directory search
        if sp and sp.visibility == "private":
            continue
        u_domain = sp.domain_code if sp else ""
        u_skills = [str(s) for s in (sp.existing_skills or [])] if sp else []
        u_interests = [str(s) for s in (sp.interests or [])] if sp else []
        headline = ((sp.headline or sp.career_ambition) if sp else u.role.title()) or u.role.title()
        inst = sp.institution_name if sp else ""
        if domain and u_domain != domain:
            continue
        if city_l and city_l not in (u.city or "").lower():
            continue
        if skill_l and not any(skill_l in s.lower() for s in u_skills):
            continue
        if ql:
            haystack = " ".join([
                u.full_name, u.zeno_id or "", u.username or "", headline,
                inst, u.country or "", u.city or "", u_domain,
                " ".join(u_skills), " ".join(u_interests),
            ]).lower()
            if not all(tok in haystack for tok in ql.split()):
                continue
        out.append({
            "id": u.id,
            "zeno_id": u.zeno_id or "",
            "full_name": u.full_name,
            "role": u.role,
            "country": u.country,
            "city": u.city or "",
            "institution": inst,
            "domain_code": u_domain,
            "skills": u_skills[:6],
            "headline": headline,
        })
    return out[:60]


@network_router.get("/connections")
def my_connections(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(Connection).filter(or_(Connection.requester_id == user.id, Connection.addressee_id == user.id)).all()
    out = []
    for c in rows:
        other_id = c.addressee_id if c.requester_id == user.id else c.requester_id
        other = db.get(User, other_id)
        out.append({
            "id": c.id,
            "peer_id": other_id,
            "peer_zeno_id": other.zeno_id if other else "",
            "peer_name": other.full_name if other else "User",
            "peer_role": other.role if other else "",
            "status": c.status,
            "direction": "outgoing" if c.requester_id == user.id else "incoming",
            "note": c.note,
        })
    return out


@network_router.post("/connections/request", status_code=201)
def request_connection(payload: ConnReqIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if payload.addressee_id == user.id:
        raise HTTPException(status_code=400, detail="Cannot connect with yourself.")
    if not db.get(User, payload.addressee_id):
        raise HTTPException(status_code=404, detail="Target user not found.")
    existing = db.query(Connection).filter(
        or_(
            (Connection.requester_id == user.id) & (Connection.addressee_id == payload.addressee_id),
            (Connection.requester_id == payload.addressee_id) & (Connection.addressee_id == user.id),
        )
    ).first()
    if existing:
        if existing.status == "blocked":
            raise HTTPException(status_code=403, detail="Unable to connect with this user.")
        return {"id": existing.id, "status": existing.status}
    c = Connection(requester_id=user.id, addressee_id=payload.addressee_id, note=payload.note[:280], status="pending")
    db.add(c)
    db.add(Notification(user_id=payload.addressee_id, category="network", title=f"Connection request from {user.full_name}", body=payload.note[:200], link_url="/network"))
    db.commit()
    db.refresh(c)
    return {"id": c.id, "status": c.status}


@network_router.patch("/connections/{conn_id}")
def respond_connection(conn_id: str, payload: ConnActionIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if payload.status not in {"accepted", "rejected", "blocked"}:
        raise HTTPException(status_code=400, detail="Invalid connection status.")
    c = db.get(Connection, conn_id)
    if not c or user.id not in {c.requester_id, c.addressee_id}:
        raise HTTPException(status_code=404, detail="Connection not found.")
    if payload.status in {"accepted", "rejected"}:
        if c.status == "blocked":
            raise HTTPException(status_code=403, detail="Blocked connections cannot be accepted or changed unilaterally.")
        if c.addressee_id != user.id:
            raise HTTPException(status_code=403, detail="Only the recipient of a connection request can accept or reject it.")
    c.status = payload.status
    if payload.status == "accepted":
        db.add(Notification(user_id=c.requester_id, category="network", title=f"{user.full_name} accepted your connection", body="You can now exchange direct messages.", link_url="/network"))
    db.commit()
    return {"id": c.id, "status": c.status}


@network_router.delete("/connections/{conn_id}")
def remove_connection(conn_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    c = db.get(Connection, conn_id)
    if not c or user.id not in {c.requester_id, c.addressee_id}:
        raise HTTPException(status_code=404, detail="Connection not found.")
    if c.status == "blocked":
        raise HTTPException(status_code=403, detail="Blocked entries cannot be unilaterally deleted.")
    db.delete(c)
    db.commit()
    return {"status": "removed"}


def _assert_not_blocked_and_connected(db: Session, user_id: str, peer_id: str) -> Connection | None:
    conn = db.query(Connection).filter(
        or_(
            (Connection.requester_id == user_id) & (Connection.addressee_id == peer_id),
            (Connection.requester_id == peer_id) & (Connection.addressee_id == user_id),
        )
    ).first()
    if conn and conn.status == "blocked":
        raise HTTPException(status_code=403, detail="Direct communication with this user is blocked.")
    return conn


@network_router.get("/messages/{peer_id}")
def get_messages(peer_id: str, q: str = "", user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conn = _assert_not_blocked_and_connected(db, user.id, peer_id)
    if not conn or conn.status != "accepted":
        raise HTTPException(status_code=403, detail="Viewing messages requires an accepted connection.")
    rows_q = db.query(DirectMessage).filter(
        or_(
            (DirectMessage.sender_id == user.id) & (DirectMessage.recipient_id == peer_id),
            (DirectMessage.sender_id == peer_id) & (DirectMessage.recipient_id == user.id),
        )
    )
    if q.strip():
        rows_q = rows_q.filter(DirectMessage.body.ilike(f"%{q.strip()}%"))
    rows = rows_q.order_by(DirectMessage.created_at.asc()).all()
    return [
        {
            "id": m.id,
            "sender_id": m.sender_id,
            "body": m.body,
            "is_read": m.is_read,
            "document_id": m.document_id,
            "attachment_name": m.attachment_name or "",
            "created_at": m.created_at.isoformat(),
        }
        for m in rows
    ]


@network_router.post("/messages/{peer_id}/read")
def mark_messages_read(peer_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    updated = (
        db.query(DirectMessage)
        .filter_by(sender_id=peer_id, recipient_id=user.id, is_read=False)
        .update({"is_read": True})
    )
    db.commit()
    return {"marked_read": updated}


@network_router.delete("/messages/{peer_id}")
def delete_conversation_messages(peer_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.query(DirectMessage).filter(
        or_(
            (DirectMessage.sender_id == user.id) & (DirectMessage.recipient_id == peer_id),
            (DirectMessage.sender_id == peer_id) & (DirectMessage.recipient_id == user.id),
        )
    ).delete(synchronize_session=False)
    db.commit()
    return {"status": "deleted"}


@network_router.post("/messages", status_code=201)
def send_direct_message(payload: DirectMessageIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conn = db.query(Connection).filter(
        or_(
            (Connection.requester_id == user.id) & (Connection.addressee_id == payload.recipient_id),
            (Connection.requester_id == payload.recipient_id) & (Connection.addressee_id == user.id),
        ),
        Connection.status == "accepted",
    ).first()
    if not conn:
        raise HTTPException(status_code=403, detail="Messaging requires an accepted connection.")
    m = DirectMessage(sender_id=user.id, recipient_id=payload.recipient_id, body=payload.body.strip())
    db.add(m)
    db.add(Notification(user_id=payload.recipient_id, category="network", title=f"Message from {user.full_name}", body=payload.body.strip()[:120], link_url="/network"))
    db.commit()
    db.refresh(m)
    return {"id": m.id, "sender_id": m.sender_id, "body": m.body, "is_read": m.is_read, "created_at": m.created_at.isoformat()}


@network_router.post("/messages/{peer_id}/attachment", status_code=201)
async def send_message_attachment(
    peer_id: str,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conn = db.query(Connection).filter(
        or_(
            (Connection.requester_id == user.id) & (Connection.addressee_id == peer_id),
            (Connection.requester_id == peer_id) & (Connection.addressee_id == user.id),
        ),
        Connection.status == "accepted",
    ).first()
    if not conn:
        raise HTTPException(status_code=403, detail="Messaging requires an accepted connection.")
    info = await save_and_extract_upload(file)
    doc = UploadedDocument(owner_id=user.id, doc_type="message_attachment", verification_status="verified", **info)
    db.add(doc)
    db.flush()
    m = DirectMessage(
        sender_id=user.id,
        recipient_id=peer_id,
        body=f"Shared attachment: {doc.original_filename}",
        document_id=doc.id,
        attachment_name=doc.original_filename,
    )
    db.add(m)
    db.commit()
    db.refresh(m)
    return {"id": m.id, "sender_id": m.sender_id, "body": m.body, "attachment_name": m.attachment_name, "document_id": m.document_id, "created_at": m.created_at.isoformat()}


@network_router.get("/communities")
def list_communities(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(Community).order_by(Community.created_at.desc()).all()
    memberships = {cm.community_id: cm.role for cm in db.query(CommunityMember).filter_by(user_id=user.id).all()}
    return [
        {
            "id": c.id,
            "name": c.name,
            "slug": c.slug,
            "category": c.category,
            "description": c.description,
            "rules": c.rules or "",
            "tags": c.tags or [],
            "is_private": bool(c.is_private),
            "member_count": db.query(CommunityMember).filter_by(community_id=c.id).count(),
            "joined": c.id in memberships,
            "my_role": memberships.get(c.id, ""),
        }
        for c in rows
    ]


@network_router.post("/communities", status_code=201)
def create_community(payload: CommunityCreateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    base_slug = re.sub(r"[^a-z0-9]+", "-", payload.name.lower()).strip("-")[:80] or "community"
    slug = base_slug
    idx = 1
    while db.query(Community).filter_by(slug=slug).first():
        idx += 1
        slug = f"{base_slug}-{idx}"
    c = Community(
        name=payload.name.strip(),
        slug=slug,
        category=payload.category.strip() or "study",
        description=payload.description.strip(),
        rules=payload.rules.strip(),
        tags=[t.strip() for t in payload.tags if t.strip()][:10],
        is_private=payload.is_private,
        created_by_id=user.id,
    )
    db.add(c)
    db.flush()
    db.add(CommunityMember(community_id=c.id, user_id=user.id, role="creator"))
    db.commit()
    db.refresh(c)
    return {"id": c.id, "name": c.name, "slug": c.slug, "joined": True, "my_role": "creator"}


@network_router.post("/communities/{comm_id}/join")
def join_community(comm_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    c = db.get(Community, comm_id)
    if not c:
        raise HTTPException(status_code=404, detail="Community not found.")
    if not db.query(CommunityMember).filter_by(community_id=c.id, user_id=user.id).first():
        db.add(CommunityMember(community_id=c.id, user_id=user.id, role="member"))
        db.commit()
    return {"joined": True}


@network_router.delete("/communities/{comm_id}/leave")
def leave_community(comm_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    m = db.query(CommunityMember).filter_by(community_id=comm_id, user_id=user.id).first()
    if m:
        db.delete(m)
        db.commit()
    return {"joined": False}


def _assert_community_access(db: Session, comm: Community, user_id: str) -> None:
    if comm.is_private:
        is_member = db.query(CommunityMember).filter_by(community_id=comm.id, user_id=user_id).first()
        if not is_member:
            raise HTTPException(status_code=403, detail="This community is private. Join first to view or participate.")


@network_router.get("/communities/{comm_id}/posts")
def list_posts(comm_id: str, post_type: str = "", user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    comm = db.get(Community, comm_id)
    if not comm:
        raise HTTPException(status_code=404, detail="Community not found.")
    _assert_community_access(db, comm, user.id)
    q = db.query(CommunityPost).filter_by(community_id=comm_id)
    if post_type:
        q = q.filter_by(post_type=post_type)
    rows = q.order_by(CommunityPost.created_at.desc()).limit(50).all()
    out = []
    for p in rows:
        author = db.get(User, p.author_id)
        comments_count = db.query(CommunityComment).filter_by(post_id=p.id).count()
        poll_tally = []
        my_vote = None
        if p.poll_options:
            votes = db.query(CommunityPollVote).filter_by(post_id=p.id).all()
            counts: dict[int, int] = {}
            for v in votes:
                counts[v.option_index] = counts.get(v.option_index, 0) + 1
                if v.user_id == user.id:
                    my_vote = v.option_index
            poll_tally = [{"label": opt, "votes": counts.get(i, 0)} for i, opt in enumerate(p.poll_options)]
        out.append({
            "id": p.id,
            "author_name": author.full_name if author else "Member",
            "author_zeno_id": author.zeno_id if author else "",
            "post_type": p.post_type,
            "title": p.title,
            "body": p.body,
            "skills_needed": p.skills_needed or [],
            "poll_tally": poll_tally,
            "my_vote": my_vote,
            "comments_count": comments_count,
            "created_at": p.created_at.isoformat(),
        })
    return out


@network_router.post("/communities/{comm_id}/posts", status_code=201)
def create_post(comm_id: str, payload: CommunityPostIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    comm = db.get(Community, comm_id)
    if not comm:
        raise HTTPException(status_code=404, detail="Community not found.")
    _assert_community_access(db, comm, user.id)
    data = payload.model_dump()
    data["poll_options"] = [o.strip() for o in data.get("poll_options", []) if o.strip()][:8]
    p = CommunityPost(community_id=comm_id, author_id=user.id, **data)
    db.add(p)
    db.commit()
    db.refresh(p)
    return {"id": p.id, "title": p.title}


@network_router.get("/posts/{post_id}/comments")
def list_post_comments(post_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    post = db.get(CommunityPost, post_id)
    if not post:
        raise HTTPException(status_code=404, detail="Post not found.")
    comm = db.get(Community, post.community_id)
    if comm:
        _assert_community_access(db, comm, user.id)
    rows = db.query(CommunityComment).filter_by(post_id=post_id).order_by(CommunityComment.created_at.asc()).all()
    out = []
    for cm in rows:
        a = db.get(User, cm.author_id)
        out.append({
            "id": cm.id,
            "author_name": a.full_name if a else "Member",
            "body": cm.body,
            "created_at": cm.created_at.isoformat(),
        })
    return out


@network_router.post("/posts/{post_id}/comments", status_code=201)
def add_post_comment(post_id: str, payload: CommunityCommentIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    post = db.get(CommunityPost, post_id)
    if not post:
        raise HTTPException(status_code=404, detail="Post not found.")
    comm = db.get(Community, post.community_id)
    if comm:
        _assert_community_access(db, comm, user.id)
    cm = CommunityComment(post_id=post_id, author_id=user.id, body=payload.body.strip())
    db.add(cm)
    db.commit()
    db.refresh(cm)
    return {"id": cm.id, "author_name": user.full_name, "body": cm.body, "created_at": cm.created_at.isoformat()}


@network_router.post("/posts/{post_id}/vote")
def vote_poll(post_id: str, payload: PollVoteIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = db.get(CommunityPost, post_id)
    if not p or not p.poll_options:
        raise HTTPException(status_code=404, detail="Poll not found.")
    comm = db.get(Community, p.community_id)
    if comm:
        _assert_community_access(db, comm, user.id)
    if payload.option_index >= len(p.poll_options):
        raise HTTPException(status_code=400, detail="Invalid poll option.")
    existing = db.query(CommunityPollVote).filter_by(post_id=post_id, user_id=user.id).first()
    if existing:
        existing.option_index = payload.option_index
    else:
        db.add(CommunityPollVote(post_id=post_id, user_id=user.id, option_index=payload.option_index))
    db.commit()
    votes = db.query(CommunityPollVote).filter_by(post_id=post_id).all()
    counts: dict[int, int] = {}
    for v in votes:
        counts[v.option_index] = counts.get(v.option_index, 0) + 1
    return {"poll_tally": [{"label": opt, "votes": counts.get(i, 0)} for i, opt in enumerate(p.poll_options)], "my_vote": payload.option_index}


@network_router.post("/reports", status_code=201)
def create_report(payload: ReportIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    r = ModerationReport(reporter_id=user.id, **payload.model_dump())
    db.add(r)
    db.commit()
    log_audit(db, actor_id=user.id, actor_role=user.role, action="moderation.report", target_type=payload.target_type, target_id=payload.target_id)
    return {"id": r.id, "status": r.status}


# --- NOTIFICATIONS ---
@notif_router.get("")
def list_notifications(
    category: str = "",
    unread_only: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Notification).filter_by(user_id=user.id)
    if category:
        q = q.filter_by(category=category)
    if unread_only:
        q = q.filter_by(is_read=False)
    rows = q.order_by(Notification.created_at.desc()).limit(50).all()
    return [
        {"id": n.id, "category": n.category, "title": n.title, "body": n.body, "link_url": n.link_url, "is_read": n.is_read, "created_at": n.created_at.isoformat()}
        for n in rows
    ]


@notif_router.post("/mark-all-read")
def mark_all_notifications_read(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    updated = db.query(Notification).filter_by(user_id=user.id, is_read=False).update({"is_read": True})
    db.commit()
    return {"marked_read": updated}


@notif_router.patch("/{notif_id}/read")
def mark_read(notif_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    n = db.query(Notification).filter_by(id=notif_id, user_id=user.id).first()
    if not n:
        raise HTTPException(status_code=404, detail="Notification not found.")
    n.is_read = True
    db.commit()
    return {"id": n.id, "is_read": True}


@notif_router.delete("/{notif_id}")
def delete_notification(notif_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    n = db.query(Notification).filter_by(id=notif_id, user_id=user.id).first()
    if not n:
        raise HTTPException(status_code=404, detail="Notification not found.")
    db.delete(n)
    db.commit()
    return {"status": "deleted"}


# --- ADMIN (TENANT SCOPED) ---
@admin_router.get("/overview")
def admin_overview(user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    u_q = db.query(User).filter_by(deleted_at=None)
    log_q = db.query(AuditLog)
    if user.institution_id:
        u_q = u_q.filter_by(institution_id=user.institution_id)
        log_q = log_q.filter_by(institution_id=user.institution_id)
    users = u_q.all()
    inst = db.get(Institution, user.institution_id) if user.institution_id else None
    logs = log_q.order_by(AuditLog.created_at.desc()).limit(50).all()
    return {
        "institution": inst.name if inst else "Global / Unassigned",
        "total_users": len(users),
        "students": sum(1 for u in users if u.role == "student"),
        "teachers": sum(1 for u in users if u.role == "teacher"),
        "parents": sum(1 for u in users if u.role == "parent"),
        "open_reports": db.query(ModerationReport).filter_by(status="open").count(),
        "recent_audit_logs": [
            {"id": l.id, "action": l.action, "actor_role": l.actor_role, "outcome": l.outcome, "target_type": l.target_type, "created_at": l.created_at.isoformat()}
            for l in logs
        ],
    }


@admin_router.get("/users")
def admin_users(user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    u_q = db.query(User).filter_by(deleted_at=None)
    if user.institution_id:
        u_q = u_q.filter_by(institution_id=user.institution_id)
    return [
        {"id": u.id, "full_name": u.full_name, "email": u.email, "role": u.role, "is_minor": u.is_minor, "is_active": u.is_active, "mfa_enabled": bool(u.mfa_enabled)}
        for u in u_q.all()
    ]


@admin_router.post("/users/{target_user_id}/revoke-sessions")
def admin_revoke_user_sessions(
    target_user_id: str,
    user: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    """Immediately revoke all refresh tokens and active access JWTs for a user (tenant-scoped)."""
    target = db.get(User, target_user_id)
    if not target or target.deleted_at is not None:
        raise HTTPException(status_code=404, detail="User not found.")
    if user.institution_id and target.institution_id != user.institution_id:
        raise HTTPException(status_code=403, detail="Cannot revoke sessions outside your institution.")
    now = datetime.now(timezone.utc)
    rows = (
        db.query(RefreshToken)
        .filter(RefreshToken.user_id == target.id, RefreshToken.revoked_at.is_(None))
        .all()
    )
    for row in rows:
        row.revoked_at = now
        row.revoked_reason = "admin_revoked"
    db.commit()
    revocation_store.revoke_user_before(target.id, get_settings().access_token_expire_minutes * 60)
    log_audit(
        db,
        actor_id=user.id,
        actor_role=user.role,
        institution_id=user.institution_id,
        action="admin.revoke_sessions",
        target_type="user",
        target_id=target.id,
        details={"revoked_refresh_tokens": len(rows)},
    )
    return {"status": "revoked", "user_id": target.id, "revoked_refresh_tokens": len(rows)}


# --- PARENT (CONSENT-GATED READ ONLY) ---
class LinkParentIn(BaseModel):
    student_email: str


@parent_router.post("/link", status_code=201)
def request_parent_link(payload: LinkParentIn, user: User = Depends(require_role("parent")), db: Session = Depends(get_db)):
    st = db.query(User).filter_by(email=payload.student_email.strip().lower(), role="student").first()
    if not st:
        raise HTTPException(status_code=404, detail="No student account found with that email.")
    existing = db.query(ParentStudentLink).filter_by(parent_id=user.id, student_id=st.id).first()
    if existing:
        return {"id": existing.id, "status": existing.status}
    link = ParentStudentLink(parent_id=user.id, student_id=st.id, status="pending")
    db.add(link)
    db.add(
        Notification(
            user_id=st.id,
            category="system",
            title="Guardian access request",
            body=f"{user.full_name} requested read-only guardian visibility of your learning progress.",
            link_url="/settings",
        )
    )
    db.commit()
    return {"id": link.id, "status": link.status}


@parent_router.get("/students")
def parent_students(user: User = Depends(require_role("parent")), db: Session = Depends(get_db)):
    links = db.query(ParentStudentLink).filter_by(parent_id=user.id).all()
    out = []
    for lnk in links:
        st = db.get(User, lnk.student_id)
        if not st:
            continue
        item: dict = {"link_id": lnk.id, "student_name": st.full_name, "status": lnk.status}
        if lnk.status == "active":
            sp = db.query(StudentProfile).filter_by(user_id=st.id).first()
            rm = db.query(Roadmap).filter_by(student_id=st.id, status="active").first()
            item["career_goal"] = sp.career_ambition if sp else ""
            item["streak_days"] = sp.current_streak_days if sp else 0
            item["consistency_score"] = sp.consistency_score if sp else 0
            item["active_roadmap"] = rm.title if rm else None
        out.append(item)
    return out


# --- PRIVACY, CONSENTS, EXPORT & DELETION (DPDP / GDPR ALIGNED) ---
class ConsentIn(BaseModel):
    consent_type: str
    granted: bool


@privacy_router.get("/consents")
def get_consents(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(Consent).filter_by(user_id=user.id).all()
    return [{"consent_type": c.consent_type, "granted": c.granted, "version": c.version} for c in rows]


@privacy_router.post("/consents")
def set_consent(payload: ConsentIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    c = db.query(Consent).filter_by(user_id=user.id, consent_type=payload.consent_type).first()
    if c:
        c.granted = payload.granted
    else:
        db.add(Consent(user_id=user.id, consent_type=payload.consent_type, granted=payload.granted))
    db.commit()
    return {"consent_type": payload.consent_type, "granted": payload.granted}


@privacy_router.get("/export")
def export_my_data(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    log_audit(db, actor_id=user.id, actor_role=user.role, action="privacy.export", target_type="user", target_id=user.id)
    records = db.query(AcademicRecord).filter_by(student_id=user.id).all()
    items = db.query(PortfolioItem).filter_by(student_id=user.id).all()
    memories = db.query(UserMemory).filter_by(user_id=user.id).all()
    return {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "user": {"id": user.id, "email": user.email, "full_name": user.full_name, "role": user.role, "country": user.country},
        "academic_records": [{"title": r.title, "subject": r.subject_name, "score": r.score, "provenance": r.provenance} for r in records],
        "portfolio_items": [{"title": i.title, "type": i.item_type, "description": i.description} for i in items],
        "ai_memories": [{"category": m.category, "content": m.content, "source": m.source} for m in memories],
    }


@privacy_router.delete("/account")
def delete_my_account(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    user.is_active = False
    user.deleted_at = datetime.now(timezone.utc)
    user.email = f"deleted-{user.id}@anonymized.local"
    user.full_name = "Deleted User"
    db.query(UserMemory).filter_by(user_id=user.id).delete()
    db.commit()
    log_audit(db, actor_id=user.id, actor_role=user.role, action="privacy.delete_account", target_type="user", target_id=user.id)
    return {"status": "account_deleted"}
