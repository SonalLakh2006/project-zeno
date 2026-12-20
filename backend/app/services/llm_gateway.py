"""Provider-independent LLM Gateway for ZENO AI Mentor, News Intel & Question Generation.

STRICT INTEGRITY GUARANTEE:
- Uses real HTTP APIs (Google Gemini, OpenAI, Anthropic, or OpenAI-compatible Local endpoints).
- Never returns fake/canned AI responses.
- Classifies errors accurately (model_deprecated, auth_invalid, rate_limited, quota_exceeded, timeout, network_error).
- Logs real usage metrics (never secrets/keys) to AIUsageLog.
- Automatically tries configured fallback models/providers on deprecation or transient failure.
"""
from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.career_models import Roadmap
from app.models.core_models import Consent, StudentProfile, User
from app.models.ecosystem_models import (
    AcademicSubject,
    AIUsageLog,
    Conversation,
    Opportunity,
    OpportunityApplication,
    UploadedDocument,
    UserMemory,
)
from app.models.learning_models import DailyPlan, SkillProficiency


class LLMUnavailableError(Exception):
    def __init__(
        self,
        message: str,
        *,
        error_code: str = "provider_unavailable",
        configured_providers: list[str] | None = None,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.configured_providers = configured_providers or []


@dataclass
class ProviderMeta:
    name: str
    model: str
    configured: bool
    note: str = ""
    fallback_models: list[str] | None = None


def classify_http_error(status_code: int, body_text: str) -> str:
    low = (body_text or "").lower()
    if status_code in {401, 403} or "api key" in low or "unauthorized" in low or "invalid_api_key" in low:
        return "auth_invalid"
    if status_code == 404 or "no longer available" in low or "not found" in low or "deprecated" in low:
        return "model_deprecated"
    if status_code == 429 or "rate limit" in low or "resource_exhausted" in low:
        return "quota_exceeded" if "quota" in low else "rate_limited"
    if status_code in {502, 503, 504}:
        return "provider_overloaded"
    return "provider_error"


def get_provider_statuses() -> list[ProviderMeta]:
    s = get_settings()
    return [
        ProviderMeta(
            "gemini",
            s.gemini_model,
            bool(s.gemini_api_key),
            "Requires GEMINI_API_KEY",
            fallback_models=s.gemini_fallback_models,
        ),
        ProviderMeta("openai", s.openai_model, bool(s.openai_api_key), "Requires OPENAI_API_KEY"),
        ProviderMeta("anthropic", s.anthropic_model, bool(s.anthropic_api_key), "Requires ANTHROPIC_API_KEY"),
        ProviderMeta(
            "local",
            s.local_llm_model or "local-model",
            bool(s.local_llm_base_url),
            "Requires ZENO_LOCAL_LLM_BASE_URL (OpenAI-compatible, e.g. Ollama)",
        ),
    ]


def _pick_providers() -> list[str]:
    s = get_settings()
    configured = [p.name for p in get_provider_statuses() if p.configured]
    order: list[str] = []
    if s.llm_primary != "auto" and s.llm_primary in configured:
        order.append(s.llm_primary)
    for name in configured:
        if name not in order:
            if s.llm_primary == "auto" or name == s.llm_fallback:
                order.append(name)
    if s.llm_fallback and s.llm_fallback in configured and s.llm_fallback not in order:
        order.append(s.llm_fallback)
    return order


def _gemini_model_candidates() -> list[str]:
    s = get_settings()
    cands: list[str] = []
    for m in [s.gemini_model, *s.gemini_fallback_models]:
        clean = m.strip().removeprefix("models/")
        if clean and clean not in cands:
            cands.append(clean)
    return cands


def record_ai_usage(
    db: Session | None,
    *,
    user_id: str | None = None,
    feature: str = "mentor",
    provider: str = "",
    model: str = "",
    prompt_chars: int = 0,
    completion_chars: int = 0,
    latency_ms: int = 0,
    status: str = "ok",
    error_code: str = "",
) -> None:
    if db is None:
        return
    try:
        db.add(
            AIUsageLog(
                user_id=user_id,
                feature=feature,
                provider=provider,
                model=model,
                prompt_chars=prompt_chars,
                completion_chars=completion_chars,
                latency_ms=latency_ms,
                status=status,
                error_code=error_code,
            )
        )
        db.commit()
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass


def build_dynamic_system_prompt(
    db: Session,
    user: User,
    user_prompt: str,
    conversation: Conversation | None = None,
) -> tuple[str, list[str]]:
    """Build minimal, privacy-respecting dynamic learner context for the mentor."""
    base_rules = (
        "You are ZENO Personal AI Mentor — an honest, intelligent, general-purpose educational, career, and research companion "
        "built by Project ZENO (Founders: Omkar & Sonal). "
        "You can answer academic, programming, mathematics, science, arts, commerce, law, medicine, teacher education "
        "(NTT, D.El.Ed, B.Ed, M.Ed, ITEP), management, vocational, competitive exam, international admissions, scholarship, "
        "research, project, communication, and general knowledge questions thoroughly. "
        "Adapt explanations to the learner's exact domain and level. Use clean Markdown formatting (headings, bullet lists, "
        "fenced code blocks, and LaTeX math where helpful). Admit uncertainty, never fabricate official exam dates, "
        "and clearly distinguish verified facts from suggestions."
    )
    sources_used: list[str] = []

    ai_consent = (
        db.query(Consent)
        .filter_by(user_id=user.id, consent_type="ai_personalization")
        .first()
    )
    if ai_consent and not ai_consent.granted:
        return base_rules + "\n(Note: The user disabled personalized profile context.)", sources_used

    ctx_lines = [
        f"User: {user.full_name} | Role: {user.role} | Country: {user.country} | Language: {user.preferred_language}"
    ]

    if user.role == "student":
        profile = db.query(StudentProfile).filter_by(user_id=user.id).first()
        if profile:
            ctx_lines.append(
                f"Education: {profile.education_level} {profile.current_year_or_class} {profile.stream_or_department} | "
                f"Domain: {profile.domain_code} | Board/Uni: {profile.board_or_university or 'not set'} | "
                f"Goal: {profile.career_ambition or 'exploring'} | Daily study capacity: {profile.daily_study_minutes} min"
            )
            if profile.subjects:
                ctx_lines.append("Subjects: " + ", ".join(str(s) for s in profile.subjects[:12]))
            if profile.existing_skills:
                ctx_lines.append("Existing Skills: " + ", ".join(str(s) for s in profile.existing_skills[:12]))
            if profile.exam_targets:
                ctx_lines.append("Target Exams: " + ", ".join(str(s) for s in profile.exam_targets[:8]))
            sources_used.append("Student Profile")

        rm = db.query(Roadmap).filter_by(student_id=user.id, status="active").first()
        if rm:
            pending = [m.title for m in rm.milestones if m.status != "completed"][:5]
            done = [m.title for m in rm.milestones if m.status == "completed"][:3]
            ctx_lines.append(
                f"Active Roadmap: {rm.title} (Readiness: {rm.readiness_score}%). "
                f"Completed sample: {', '.join(done) or 'none yet'}. Next milestones: {', '.join(pending) or 'All completed'}"
            )
            sources_used.append("Active Roadmap")

        today_plan = (
            db.query(DailyPlan)
            .filter_by(student_id=user.id)
            .order_by(DailyPlan.plan_date.desc())
            .first()
        )
        if today_plan and today_plan.tasks:
            t_summary = [f"{t.title} [{t.status}]" for t in today_plan.tasks[:6]]
            ctx_lines.append(f"Latest Daily Plan ({today_plan.plan_date}): {'; '.join(t_summary)}")
            sources_used.append("Daily Plan")

        profs = (
            db.query(SkillProficiency)
            .filter(SkillProficiency.student_id == user.id, SkillProficiency.evidence_count > 0)
            .order_by(SkillProficiency.proficiency_score.asc())
            .all()
        )
        if profs:
            weak = [w for w in profs if w.proficiency_score < 60]
            strong = [s for s in reversed(profs) if s.proficiency_score >= 70]
            if weak:
                ctx_lines.append("Weak Areas (assessment-verified): " + ", ".join(f"{w.competency_name} ({int(w.proficiency_score)}%)" for w in weak[:5]))
            if strong:
                ctx_lines.append("Strong Areas (assessment-verified): " + ", ".join(f"{s.competency_name} ({int(s.proficiency_score)}%)" for s in strong[:5]))
            sources_used.append("Skill Assessments")

        exams = (
            db.query(AcademicSubject)
            .filter(AcademicSubject.student_id == user.id, AcademicSubject.exam_date != None)
            .order_by(AcademicSubject.exam_date.asc())
            .limit(4)
            .all()
        )
        if exams:
            ctx_lines.append("Upcoming Exams: " + ", ".join(f"{e.name} ({e.exam_date})" for e in exams))
            sources_used.append("Exam Schedule")

        tracked = (
            db.query(OpportunityApplication, Opportunity)
            .join(Opportunity, Opportunity.id == OpportunityApplication.opportunity_id)
            .filter(OpportunityApplication.user_id == user.id)
            .limit(4)
            .all()
        )
        if tracked:
            opp_lines = [
                f"{o.title} [{a.status}]" + (f" due {a.custom_deadline or o.application_deadline}" if (a.custom_deadline or o.application_deadline) else "")
                for a, o in tracked
            ]
            ctx_lines.append("Tracked Opportunities: " + "; ".join(opp_lines))
            sources_used.append("Tracked Opportunities")

    # Attached documents in this conversation (strictly scoped to current user!)
    if conversation and conversation.attached_document_ids:
        docs = (
            db.query(UploadedDocument)
            .filter(
                UploadedDocument.id.in_(conversation.attached_document_ids),
                UploadedDocument.owner_id == user.id,
            )
            .all()
        )
        doc_snippets = []
        for d in docs[:3]:
            if d.extracted_text:
                doc_snippets.append(f"[Document: {d.original_filename}]\n{d.extracted_text[:3500]}")
        if doc_snippets:
            ctx_lines.append("ATTACHED DOCUMENTS:\n" + "\n\n".join(doc_snippets))
            sources_used.append("Attached Documents")

    # Relevant persistent memories (keyword overlap + recency)
    memories = (
        db.query(UserMemory)
        .filter_by(user_id=user.id, is_active=True)
        .order_by(UserMemory.updated_at.desc())
        .limit(20)
        .all()
    )
    if memories:
        q_words = {w.lower().strip(".,?!") for w in user_prompt.split() if len(w) > 3}
        scored = []
        for m in memories:
            m_words = {w.lower().strip(".,?!") for w in m.content.split()}
            overlap = len(q_words & m_words)
            scored.append((overlap, m))
        scored.sort(key=lambda x: x[0], reverse=True)
        picked = [m for _, m in scored[:6]]
        ctx_lines.append("Remembered User Context:\n" + "\n".join(f"- [{m.category}] {m.content}" for m in picked))
        sources_used.append("Persistent Memories")

    return base_rules + "\n\n--- LIVE LEARNER CONTEXT ---\n" + "\n".join(ctx_lines), sources_used


async def _stream_openai_compat(
    base_url: str,
    api_key: str,
    model: str,
    system_prompt: str,
    messages: list[dict],
) -> AsyncIterator[str]:
    payload = {
        "model": model,
        "stream": True,
        "messages": [{"role": "system", "content": system_prompt}, *messages],
    }
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    async with httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=10.0)) as client:
        async with client.stream("POST", f"{base_url.rstrip('/')}/chat/completions", json=payload, headers=headers) as resp:
            if resp.status_code >= 400:
                body = redact_secrets((await resp.aread()).decode("utf-8", errors="replace")[:350])
                code = classify_http_error(resp.status_code, body)
                raise LLMUnavailableError(f"API HTTP {resp.status_code}: {body}", error_code=code)
            async for line in resp.aiter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                    delta = chunk["choices"][0].get("delta", {}).get("content")
                    if delta:
                        yield delta
                except (KeyError, IndexError, json.JSONDecodeError):
                    continue


def redact_secrets(text: str) -> str:
    """Scrub any configured API key values from outgoing error messages/logs."""
    out = text or ""
    s = get_settings()
    for secret in (s.gemini_api_key, s.openai_api_key, s.anthropic_api_key):
        if secret and len(secret) >= 8 and secret in out:
            out = out.replace(secret, "[REDACTED]")
    return out


async def _stream_gemini(
    api_key: str,
    model: str,
    system_prompt: str,
    messages: list[dict],
) -> AsyncIterator[str]:
    clean_model = model.strip().removeprefix("models/")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{clean_model}:streamGenerateContent?alt=sse"
    headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}
    contents = [
        {"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
        for m in messages
    ]
    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": contents,
    }
    async with httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=10.0)) as client:
        async with client.stream("POST", url, json=payload, headers=headers) as resp:
            if resp.status_code >= 400:
                body = redact_secrets((await resp.aread()).decode("utf-8", errors="replace")[:350])
                code = classify_http_error(resp.status_code, body)
                raise LLMUnavailableError(
                    f"Gemini ({clean_model}) returned HTTP {resp.status_code}: {body}",
                    error_code=code,
                )
            async for line in resp.aiter_lines():
                if not line.startswith("data:"):
                    continue
                raw = line[5:].strip()
                if not raw:
                    continue
                try:
                    chunk = json.loads(raw)
                    for cand in chunk.get("candidates", []):
                        for part in cand.get("content", {}).get("parts", []):
                            if "text" in part and part["text"]:
                                yield part["text"]
                except json.JSONDecodeError:
                    continue


async def _stream_anthropic(
    api_key: str,
    model: str,
    system_prompt: str,
    messages: list[dict],
) -> AsyncIterator[str]:
    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    payload = {
        "model": model,
        "max_tokens": 2048,
        "stream": True,
        "system": system_prompt,
        "messages": [{"role": m["role"], "content": m["content"]} for m in messages],
    }
    async with httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=10.0)) as client:
        async with client.stream("POST", "https://api.anthropic.com/v1/messages", json=payload, headers=headers) as resp:
            if resp.status_code >= 400:
                body = redact_secrets((await resp.aread()).decode("utf-8", errors="replace")[:350])
                code = classify_http_error(resp.status_code, body)
                raise LLMUnavailableError(f"Anthropic HTTP {resp.status_code}: {body}", error_code=code)
            async for line in resp.aiter_lines():
                if not line.startswith("data:"):
                    continue
                raw = line[5:].strip()
                if not raw:
                    continue
                try:
                    ev = json.loads(raw)
                    if ev.get("type") == "content_block_delta":
                        text = ev.get("delta", {}).get("text")
                        if text:
                            yield text
                except json.JSONDecodeError:
                    continue


def select_active_provider() -> tuple[str, str]:
    order = _pick_providers()
    if not order:
        raise LLMUnavailableError(
            "No live LLM provider is configured. Set GEMINI_API_KEY, OPENAI_API_KEY, ANTHROPIC_API_KEY, "
            "or ZENO_LOCAL_LLM_BASE_URL in backend/.env to enable ZENO AI Mentor. "
            "ZENO never generates simulated or fake AI responses.",
            error_code="not_configured",
        )
    s = get_settings()
    name = order[0]
    model_map = {
        "openai": s.openai_model,
        "gemini": s.gemini_model,
        "anthropic": s.anthropic_model,
        "local": s.local_llm_model or "local-model",
    }
    return name, model_map[name]


async def stream_mentor_response(
    system_prompt: str,
    messages: list[dict],
) -> AsyncIterator[tuple[str, str, str]]:
    """Yield (provider, model, token_text) tuples with real fallback across models & providers."""
    s = get_settings()
    order = _pick_providers()
    if not order:
        raise LLMUnavailableError(
            "No live LLM provider is configured. Set GEMINI_API_KEY, OPENAI_API_KEY, ANTHROPIC_API_KEY, "
            "or ZENO_LOCAL_LLM_BASE_URL in backend/.env.",
            error_code="not_configured",
        )

    last_err: Exception | None = None
    last_code = "provider_error"

    for provider in order:
        if provider == "gemini":
            for cand_model in _gemini_model_candidates():
                yielded_any = False
                for attempt in range(2):
                    try:
                        async for tok in _stream_gemini(s.gemini_api_key, cand_model, system_prompt, messages):
                            yielded_any = True
                            yield ("gemini", cand_model, tok)
                        return
                    except LLMUnavailableError as exc:
                        last_err = exc
                        last_code = exc.error_code
                        if yielded_any:
                            raise
                        if exc.error_code in {"provider_overloaded", "rate_limited"} and attempt == 0:
                            await asyncio.sleep(0.8)
                            continue
                        if exc.error_code == "auth_invalid":
                            raise
                        break  # Try next fallback model
                    except (httpx.TimeoutException, httpx.ConnectError) as exc:
                        last_err = exc
                        last_code = "timeout" if isinstance(exc, httpx.TimeoutException) else "network_error"
                        if attempt == 0:
                            await asyncio.sleep(0.5)
                            continue
                        break
            continue

        try:
            if provider == "openai":
                async for tok in _stream_openai_compat("https://api.openai.com/v1", s.openai_api_key, s.openai_model, system_prompt, messages):
                    yield ("openai", s.openai_model, tok)
                return
            if provider == "local":
                async for tok in _stream_openai_compat(s.local_llm_base_url, "", s.local_llm_model or "local-model", system_prompt, messages):
                    yield ("local", s.local_llm_model or "local-model", tok)
                return
            if provider == "anthropic":
                async for tok in _stream_anthropic(s.anthropic_api_key, s.anthropic_model, system_prompt, messages):
                    yield ("anthropic", s.anthropic_model, tok)
                return
        except LLMUnavailableError as exc:
            last_err = exc
            last_code = exc.error_code
            continue
        except Exception as exc:
            last_err = exc
            last_code = "network_error"
            continue

    raise LLMUnavailableError(
        f"All configured AI providers/models failed ({last_code}): {redact_secrets(str(last_err))}",
        error_code=last_code,
    )


async def generate_completion(
    system_prompt: str,
    user_prompt: str,
    *,
    db: Session | None = None,
    user_id: str | None = None,
    feature: str = "general",
) -> tuple[str, str, str]:
    """Single-turn non-streaming completion returning (provider, model, full_text)."""
    t0 = time.monotonic()
    chunks: list[str] = []
    used_provider = ""
    used_model = ""
    try:
        async for prov, mod, tok in stream_mentor_response(
            system_prompt, [{"role": "user", "content": user_prompt}]
        ):
            used_provider, used_model = prov, mod
            chunks.append(tok)
        full = "".join(chunks)
        record_ai_usage(
            db,
            user_id=user_id,
            feature=feature,
            provider=used_provider,
            model=used_model,
            prompt_chars=len(system_prompt) + len(user_prompt),
            completion_chars=len(full),
            latency_ms=int((time.monotonic() - t0) * 1000),
            status="ok",
        )
        return used_provider, used_model, full
    except LLMUnavailableError as exc:
        record_ai_usage(
            db,
            user_id=user_id,
            feature=feature,
            provider=used_provider,
            model=used_model,
            prompt_chars=len(system_prompt) + len(user_prompt),
            latency_ms=int((time.monotonic() - t0) * 1000),
            status="error",
            error_code=exc.error_code,
        )
        raise


async def probe_provider_health() -> dict:
    """Perform a real lightweight check on configured AI providers (never reveals API keys)."""
    order = _pick_providers()
    if not order:
        return {
            "healthy": False,
            "error_code": "not_configured",
            "message": "No AI provider credentials are configured.",
            "providers": [
                {"name": p.name, "model": p.model, "configured": p.configured}
                for p in get_provider_statuses()
            ],
        }
    t0 = time.monotonic()
    try:
        prov, mod, text = await generate_completion(
            "Respond with exactly OK.",
            "Health check",
            feature="health",
        )
        return {
            "healthy": True,
            "active_provider": prov,
            "active_model": mod,
            "latency_ms": int((time.monotonic() - t0) * 1000),
            "sample_response": text.strip()[:20],
            "providers": [
                {"name": p.name, "model": p.model, "configured": p.configured}
                for p in get_provider_statuses()
            ],
        }
    except LLMUnavailableError as exc:
        return {
            "healthy": False,
            "error_code": exc.error_code,
            "latency_ms": int((time.monotonic() - t0) * 1000),
            "message": str(exc),
            "providers": [
                {"name": p.name, "model": p.model, "configured": p.configured}
                for p in get_provider_statuses()
            ],
        }
