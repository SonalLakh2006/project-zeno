"""Professional CBT Engine: Validation, Deduplication, AI Batch Generation,
Verified Bank Fallback, Evaluation, Topic Ledger & AI Performance Analysis.

Integrity Rules:
- Never fabricates fake questions and claims they are AI-generated.
- Validates every AI-generated question for clarity, options, answer validity, and duplicates.
- Honestly tags question_source as 'ai_generated', 'hybrid', or 'verified_bank'.
- Never auto-publishes teacher-exam AI drafts.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.core_models import Notification, StudentProfile
from app.models.ecosystem_models import (
    CbtTopicPerformance,
    QuestionBankItem,
)
from app.models.learning_models import Assessment, Recommendation
from app.services.llm_gateway import LLMUnavailableError, generate_completion

VALID_Q_TYPES = {
    "mcq",
    "multi_select",
    "true_false",
    "short_answer",
    "long_answer",
    "numerical",
    "coding",
    "case_study",
}

MODE_PRESETS = [
    {"code": "quick", "label": "Quick Test", "question_count": 10, "default_minutes": 15, "description": "Fast diagnostic check on a focused topic."},
    {"code": "practice", "label": "Practice Test", "question_count": 20, "default_minutes": 30, "description": "Structured drill with mixed difficulties."},
    {"code": "standard", "label": "Standard Assessment", "question_count": 50, "default_minutes": 60, "description": "Full competitive-style 50-question CBT exam."},
    {"code": "advanced", "label": "Advanced Assessment", "question_count": 75, "default_minutes": 90, "description": "Deep multi-topic mastery test."},
    {"code": "comprehensive", "label": "Comprehensive Assessment", "question_count": 100, "default_minutes": 120, "description": "End-to-end mock examination."},
]

DOMAIN_HINTS = {
    "engineering": "programming, DSA, DBMS, operating systems, computer networks, engineering math, and real-world system design",
    "medical": "biology, anatomy, physiology, pharmacology, pathology, clinical case studies, and medical reasoning",
    "commerce": "accounting standards, micro/macroeconomics, taxation, corporate law, auditing, and financial management",
    "arts_humanities": "history, geography, political science, psychology, sociology, literature, and critical analysis",
    "teacher_education": "child development & pedagogy (Piaget, Vygotsky, Kohlberg), educational psychology, curriculum design, micro-teaching, classroom management, inclusive education, FLN, and assessment/evaluation",
    "law": "constitutional law, contracts, torts, criminal procedure, IRAC legal reasoning, and landmark cases",
    "management": "strategy, marketing (STP/4Ps), operations, organizational behavior, unit economics, and business case analysis",
    "defence_govt": "Indian polity, modern history, economy, geography, quantitative aptitude, reasoning, and current policy awareness",
    "science": "experimental method, physics, chemistry, mathematics, statistics, biology, and scientific reasoning",
    "school": "age-appropriate NCERT/board concepts across math, science, social studies, and comprehension",
}


def _norm_prompt(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def validate_and_dedupe_questions(raw_list: list[dict], default_subject: str, default_topic: str) -> list[dict]:
    """Validate structure, answer keys, and eliminate duplicate prompts."""
    seen: set[str] = set()
    clean: list[dict] = []
    for raw in raw_list:
        if not isinstance(raw, dict):
            continue
        prompt = str(raw.get("prompt", "")).strip()
        if len(prompt) < 10:
            continue
        key = _norm_prompt(prompt)
        if not key or key in seen:
            continue

        qtype = str(raw.get("question_type", "mcq")).strip().lower()
        if qtype not in VALID_Q_TYPES:
            qtype = "mcq"

        options = raw.get("options") or []
        if not isinstance(options, list):
            options = []
        options = [str(o).strip() for o in options if str(o).strip()]

        correct = raw.get("correct_answer", raw.get("answer", 0))
        if qtype == "true_false":
            options = ["True", "False"]
            if isinstance(correct, bool):
                correct = 0 if correct else 1
            elif str(correct).strip().lower() in {"true", "0", "yes"}:
                correct = 0
            else:
                correct = 1
        elif qtype == "mcq":
            if len(options) < 2:
                continue
            try:
                idx = int(correct)
            except (TypeError, ValueError):
                idx = 0
            if idx < 0 or idx >= len(options):
                continue
            correct = idx
        elif qtype == "multi_select":
            if len(options) < 2:
                continue
            if not isinstance(correct, list):
                correct = [0]
            valid_idxs = sorted({int(x) for x in correct if str(x).isdigit() and 0 <= int(x) < len(options)})
            if not valid_idxs:
                continue
            correct = valid_idxs
        elif qtype == "numerical":
            try:
                float(correct)
            except (TypeError, ValueError):
                continue

        marks = raw.get("marks", 1.0)
        try:
            marks_f = round(max(0.5, min(20.0, float(marks))), 2)
        except (TypeError, ValueError):
            marks_f = 1.0

        diff = str(raw.get("difficulty", "medium")).strip().lower()
        if diff not in {"easy", "medium", "hard"}:
            diff = "medium"

        seen.add(key)
        clean.append({
            "id": f"q{len(clean) + 1}",
            "question_type": qtype,
            "subject": str(raw.get("subject") or default_subject).strip()[:120],
            "topic": str(raw.get("topic") or default_topic or default_subject).strip()[:150],
            "difficulty": diff,
            "prompt": prompt,
            "options": options,
            "correct_answer": correct,
            "explanation": str(raw.get("explanation", "")).strip()[:800],
            "image_url": str(raw.get("image_url", "")).strip()[:400],
            "marks": marks_f,
        })
    return clean


def _load_verified_bank_questions(
    db: Session,
    *,
    subject: str,
    domain_code: str,
    topics: list[str],
    limit: int,
    exclude_norms: set[str],
) -> list[dict]:
    """Pull real verified questions from QuestionBankItem + seeded Assessment tables."""
    results: list[dict] = []
    subj_l = (subject or "").lower().strip()
    topic_ls = [t.lower().strip() for t in (topics or []) if t.strip()]

    bank_rows = db.query(QuestionBankItem).filter(QuestionBankItem.approved == True).all()
    for r in bank_rows:
        match_subj = not subj_l or subj_l in (r.subject or "").lower() or (r.domain_code or "") == domain_code
        match_topic = not topic_ls or any(t in (r.topic or "").lower() or t in (r.prompt or "").lower() for t in topic_ls)
        if not match_subj and not match_topic:
            continue
        np = _norm_prompt(r.prompt)
        if np in exclude_norms:
            continue
        exclude_norms.add(np)
        results.append({
            "question_type": r.question_type,
            "subject": r.subject or subject,
            "topic": r.topic or (topics[0] if topics else subject),
            "difficulty": r.difficulty or "medium",
            "prompt": r.prompt,
            "options": r.options or [],
            "correct_answer": r.correct_answer,
            "explanation": r.explanation or "",
            "marks": r.marks or 1.0,
        })
        if len(results) >= limit:
            return results

    # Seeded verified diagnostic assessments matching domain or subject
    seed_rows = db.query(Assessment).all()
    for a in seed_rows:
        if domain_code and a.domain_code != domain_code and subj_l not in a.title.lower():
            continue
        for q in (a.questions or []):
            np = _norm_prompt(q.get("prompt", ""))
            if not np or np in exclude_norms:
                continue
            exclude_norms.add(np)
            results.append({
                "question_type": "mcq",
                "subject": subject or a.title,
                "topic": q.get("topic") or a.competency_code,
                "difficulty": a.difficulty or "medium",
                "prompt": q.get("prompt", ""),
                "options": q.get("options", []),
                "correct_answer": q.get("answer", 0),
                "explanation": q.get("explanation", ""),
                "marks": 1.0,
            })
            if len(results) >= limit:
                return results
    return results


def _parse_json_array(text: str) -> list[dict]:
    if not text:
        return []
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    match = re.search(r"\[[\s\S]*\]", cleaned)
    if not match:
        return []
    try:
        data = json.loads(match.group(0))
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []


async def generate_cbt_questions(
    db: Session,
    *,
    user_id: str,
    subject: str,
    topics: list[str],
    domain_code: str,
    difficulty: str,
    exam_format: str,
    question_count: int,
    use_ai: bool = True,
) -> dict:
    """Generate validated, deduplicated CBT questions using real LLM batching,
    honestly falling back to verified question bank if AI fails or returns short.
    """
    topic_str = ", ".join(topics) if topics else subject
    domain_hint = DOMAIN_HINTS.get(domain_code, "core domain concepts, application scenarios, and analytical reasoning")

    ai_questions: list[dict] = []
    ai_provider = ""
    ai_model = ""
    ai_error = ""
    seen_norms: set[str] = set()

    if use_ai:
        remaining = question_count
        batch_size = 20 if question_count >= 20 else question_count
        max_batches = min(6, (question_count + batch_size - 1) // batch_size + 1)
        format_rule = (
            "Use a realistic competitive-exam mix: ~65% mcq (4 options), ~15% multi_select (4 options, correct_answer is array of 0-based indices), "
            "~10% true_false (options ['True','False'], correct_answer 0 for True or 1 for False), "
            "~10% numerical (options [], correct_answer is number) or short_answer/case_study."
            if exam_format == "mixed"
            else f"Prefer question_type='{exam_format}'."
        )
        for batch_idx in range(max_batches):
            if remaining <= 0:
                break
            ask = min(batch_size, remaining)
            avoid_sample = list(seen_norms)[:12]
            sys_prompt = (
                "You are an expert competitive examination question author for Project ZENO. "
                "Return ONLY a valid JSON array of original, rigorous, unambiguous questions. "
                "No markdown prose outside the JSON array. Every object MUST have: "
                "prompt (string, >=15 chars), question_type (mcq|multi_select|true_false|numerical|short_answer|coding|case_study), "
                "topic (string), difficulty (easy|medium|hard), options (array of strings; 4 items for mcq/multi_select; ['True','False'] for true_false; [] otherwise), "
                "correct_answer (0-based int for mcq/true_false, int array for multi_select, number for numerical, concise reference text for others), "
                "explanation (concise string), marks (number, default 1)."
            )
            user_prompt = (
                f"Domain: {domain_code} ({domain_hint})\n"
                f"Subject: {subject}\nTopics: {topic_str}\n"
                f"Difficulty target: {difficulty}\n"
                f"Question count for this batch (#{batch_idx + 1}): {ask}\n"
                f"Format instruction: {format_rule}\n"
                "Rules: Real-world application scenarios, conceptual depth, no trivial or repetitive questions, "
                "no answer patterns (vary correct option index evenly)."
                + (f"\nAvoid repeating concepts matching: {avoid_sample}" if avoid_sample else "")
            )
            try:
                prov, mod, raw_text = await generate_completion(
                    sys_prompt, user_prompt, db=db, user_id=user_id, feature="cbt_generate"
                )
                ai_provider, ai_model = prov, mod
                parsed = _parse_json_array(raw_text)
                validated = validate_and_dedupe_questions(parsed, subject, topics[0] if topics else subject)
                added_here = 0
                for q in validated:
                    np = _norm_prompt(q["prompt"])
                    if np not in seen_norms and remaining > 0:
                        seen_norms.add(np)
                        ai_questions.append(q)
                        remaining -= 1
                        added_here += 1
                if added_here == 0:
                    break
            except LLMUnavailableError as exc:
                ai_error = str(exc)
                break

    final_questions = list(ai_questions)
    bank_used = 0
    if len(final_questions) < question_count:
        needed = question_count - len(final_questions)
        bank_raw = _load_verified_bank_questions(
            db,
            subject=subject,
            domain_code=domain_code,
            topics=topics,
            limit=needed,
            exclude_norms=seen_norms,
        )
        bank_valid = validate_and_dedupe_questions(bank_raw, subject, topics[0] if topics else subject)
        for q in bank_valid[:needed]:
            final_questions.append(q)
            bank_used += 1

    # Re-index IDs sequentially q1..qN
    for i, q in enumerate(final_questions, start=1):
        q["id"] = f"q{i}"

    if len(ai_questions) > 0 and bank_used == 0:
        source = "ai_generated"
        note = f"Generated {len(ai_questions)} validated original question(s) via {ai_provider}/{ai_model}."
    elif len(ai_questions) > 0 and bank_used > 0:
        source = "hybrid"
        note = (
            f"{len(ai_questions)} question(s) generated via {ai_provider}/{ai_model} and "
            f"{bank_used} supplemented from the verified question bank."
        )
    elif bank_used > 0:
        source = "verified_bank"
        note = (
            f"Supplied {bank_used} verified question(s) from ZENO's question bank."
            + (f" (AI unavailable: {ai_error[:160]})" if ai_error else "")
        )
    else:
        source = "unavailable"
        note = ai_error or "No AI provider available and no matching verified questions exist in the question bank yet."

    return {
        "questions": final_questions,
        "question_source": source,
        "ai_count": len(ai_questions),
        "bank_count": bank_used,
        "ai_provider": ai_provider,
        "ai_model": ai_model,
        "source_note": note,
    }


def evaluate_cbt_questions(
    questions: list[dict],
    answers: dict,
    question_times: dict,
    *,
    subject: str,
    started_at: datetime,
    negative_marking: float = 0.0,
    passing_marks: float = 0.0,
    manual_scores: dict | None = None,
) -> dict:
    """Authoritative server-side scoring, topic/difficulty analytics & weak/strong detection."""
    manual_scores = manual_scores or {}
    correct = 0
    incorrect = 0
    unanswered = 0
    raw_score = 0.0
    max_possible = sum(float(q.get("marks", 1.0)) for q in questions) or 1.0
    topic_stats: dict[str, dict] = {}
    diff_stats: dict[str, dict] = {}
    subj_stats: dict[str, dict] = {}
    breakdown = []
    pending_manual_count = 0

    for q in questions:
        qid = q["id"]
        qtype = q.get("question_type", "mcq")
        q_subj = q.get("subject") or subject or "General"
        topic = q.get("topic") or q_subj
        diff = q.get("difficulty") or "medium"
        marks = float(q.get("marks", 1.0))
        given = answers.get(qid)
        expected = q.get("correct_answer", q.get("answer"))
        time_sec = int(question_times.get(qid, 0) or 0)

        for bucket, key in ((topic_stats, topic), (diff_stats, diff), (subj_stats, q_subj)):
            bucket.setdefault(key, {"correct": 0, "incorrect": 0, "unanswered": 0, "total": 0})
            bucket[key]["total"] += 1

        is_blank = (
            given is None
            or (isinstance(given, str) and not given.strip())
            or (isinstance(given, list) and len(given) == 0)
        )
        needs_manual = qtype in {"short_answer", "long_answer", "coding", "case_study"}
        is_ok: bool | None = False
        awarded = 0.0

        if is_blank:
            unanswered += 1
            topic_stats[topic]["unanswered"] += 1
            diff_stats[diff]["unanswered"] += 1
            subj_stats[q_subj]["unanswered"] += 1
            is_ok = False
        elif needs_manual:
            if qid in manual_scores:
                awarded = max(0.0, min(marks, float(manual_scores[qid])))
                raw_score += awarded
                is_ok = awarded >= marks * 0.6
                if is_ok:
                    correct += 1
                    topic_stats[topic]["correct"] += 1
                    diff_stats[diff]["correct"] += 1
                    subj_stats[q_subj]["correct"] += 1
                else:
                    incorrect += 1
                    topic_stats[topic]["incorrect"] += 1
                    diff_stats[diff]["incorrect"] += 1
                    subj_stats[q_subj]["incorrect"] += 1
            else:
                pending_manual_count += 1
                is_ok = None
        else:
            if qtype in {"mcq", "true_false"}:
                is_ok = str(given) == str(expected)
            elif qtype == "multi_select":
                g_set = {str(x) for x in (given if isinstance(given, list) else [given])}
                e_set = {str(x) for x in (expected if isinstance(expected, list) else [expected])}
                is_ok = g_set == e_set
            elif qtype == "numerical":
                try:
                    is_ok = abs(float(given) - float(expected)) <= 0.01
                except (TypeError, ValueError):
                    is_ok = False

            if is_ok:
                correct += 1
                awarded = marks
                raw_score += marks
                topic_stats[topic]["correct"] += 1
                diff_stats[diff]["correct"] += 1
                subj_stats[q_subj]["correct"] += 1
            else:
                incorrect += 1
                awarded = -float(negative_marking or 0.0)
                raw_score += awarded
                topic_stats[topic]["incorrect"] += 1
                diff_stats[diff]["incorrect"] += 1
                subj_stats[q_subj]["incorrect"] += 1

        breakdown.append({
            "question_id": qid,
            "prompt": q.get("prompt", ""),
            "question_type": qtype,
            "subject": q_subj,
            "topic": topic,
            "difficulty": diff,
            "marks": marks,
            "awarded": round(awarded, 2),
            "options": q.get("options", []),
            "given": given,
            "expected": expected,
            "correct": is_ok,
            "needs_manual_review": needs_manual and (not is_blank) and (qid not in manual_scores),
            "time_spent_seconds": time_sec,
            "explanation": q.get("explanation", ""),
        })

    final_score = round(max(0.0, raw_score), 2)
    pct = round((final_score / max_possible) * 100.0, 1) if max_possible else 0.0
    attempted = correct + incorrect
    accuracy = round((correct / attempted) * 100.0, 1) if attempted else 0.0
    now = datetime.now(timezone.utc)
    st = started_at if started_at.tzinfo else started_at.replace(tzinfo=timezone.utc)
    time_spent = max(0, int((now - st).total_seconds()))

    weak_topics = []
    strong_topics = []
    for t, stt in topic_stats.items():
        if stt["total"] == 0:
            continue
        t_pct = round((stt["correct"] / stt["total"]) * 100.0, 1)
        stt["accuracy_percent"] = t_pct
        if t_pct < 60:
            weak_topics.append(t)
        elif t_pct >= 75:
            strong_topics.append(t)

    recommendations = []
    if weak_topics:
        recommendations.append(f"Prioritize revision on weak topic(s): {', '.join(weak_topics[:5])}.")
        recommendations.append("Practice 5–10 application problems on these gaps, then take a Quick 10-question re-test.")
    if unanswered > 0:
        recommendations.append(f"{unanswered} question(s) left unanswered — practice timed pacing on your next mock.")
    if not weak_topics and pct >= 75:
        recommendations.append("Strong mastery across tested topics. Advance to the next syllabus stage or a harder difficulty level.")

    return {
        "score": final_score,
        "max_possible_marks": round(max_possible, 2),
        "percentage": pct,
        "accuracy_percent": accuracy,
        "correct_count": correct,
        "incorrect_count": incorrect,
        "unanswered_count": unanswered,
        "pending_manual_review": pending_manual_count,
        "passed": final_score >= passing_marks if passing_marks else pct >= 40.0,
        "time_spent_seconds": time_spent,
        "subject_wise": subj_stats,
        "topic_wise": topic_stats,
        "difficulty_wise": diff_stats,
        "weak_topics": weak_topics,
        "strong_topics": strong_topics,
        "recommendations": recommendations,
        "breakdown": breakdown,
    }


def record_topic_performance_and_plan_feedback(
    db: Session,
    *,
    student_id: str,
    domain_code: str,
    subject: str,
    analytics: dict,
    exam_title: str,
) -> None:
    """Connect CBT results directly into CbtTopicPerformance, Recommendations & Notifications."""
    now = datetime.now(timezone.utc)
    for topic, stt in (analytics.get("topic_wise") or {}).items():
        row = (
            db.query(CbtTopicPerformance)
            .filter_by(student_id=student_id, subject=subject, topic=topic)
            .first()
        )
        if not row:
            row = CbtTopicPerformance(
                student_id=student_id,
                domain_code=domain_code or "general",
                subject=subject,
                topic=topic,
                attempts_count=1,
                correct_total=stt["correct"],
                questions_total=stt["total"],
                accuracy_percent=round((stt["correct"] / max(1, stt["total"])) * 100.0, 1),
                last_tested_at=now,
            )
            db.add(row)
        else:
            row.attempts_count += 1
            row.correct_total += stt["correct"]
            row.questions_total += stt["total"]
            row.accuracy_percent = round((row.correct_total / max(1, row.questions_total)) * 100.0, 1)
            row.last_tested_at = now

    weak = analytics.get("weak_topics") or []
    if weak:
        weak_str = ", ".join(weak[:4])
        db.add(
            Recommendation(
                student_id=student_id,
                category="weakness",
                observation=f"In CBT exam '{exam_title}' ({analytics['percentage']}%), you scored below 60% in: {weak_str}.",
                why_it_matters="Resolving weak subtopics immediately prevents score drops in future comprehensive exams.",
                suggested_action=f"Revise {weak_str}, ask the AI Mentor for worked examples, and take a Quick 10-question re-test.",
                action_payload={"route": "/assessments", "weak_topics": weak[:5], "subject": subject},
            )
        )
        db.add(
            Notification(
                user_id=student_id,
                category="assessment",
                title=f"CBT Analysis Ready: {exam_title}",
                body=f"Score: {analytics['percentage']}%. Focus areas flagged: {weak_str}.",
                link_url="/assessments",
            )
        )


async def generate_ai_performance_analysis(
    db: Session,
    *,
    user_id: str,
    subject: str,
    exam_title: str,
    analytics: dict,
) -> dict:
    """Real LLM post-exam diagnostic coaching — honest unavailability if no provider works."""
    profile = db.query(StudentProfile).filter_by(user_id=user_id).first()
    domain = profile.domain_code if profile else "general"
    topic_summary = {
        t: f"{v.get('correct', 0)}/{v.get('total', 0)} ({v.get('accuracy_percent', 0)}%)"
        for t, v in (analytics.get("topic_wise") or {}).items()
    }
    sys_prompt = (
        "You are ZENO AI Performance Coach. Analyze the student's actual CBT examination data concisely. "
        "Do NOT invent scores or topics. Return clear structured advice with: "
        "1. Key Strengths (skip recommending mastery topics again), "
        "2. Priority Weak Areas, 3. 5-Step Next Study Action Plan, 4. When to Retest."
    )
    user_prompt = (
        f"Domain: {domain}\nExam: {exam_title}\nSubject: {subject}\n"
        f"Score: {analytics.get('score')}/{analytics.get('max_possible_marks')} ({analytics.get('percentage')}%)\n"
        f"Accuracy: {analytics.get('accuracy_percent')}% | Correct: {analytics.get('correct_count')} | "
        f"Incorrect: {analytics.get('incorrect_count')} | Unanswered: {analytics.get('unanswered_count')}\n"
        f"Topic-wise breakdown: {json.dumps(topic_summary)}\n"
        f"Weak topics: {analytics.get('weak_topics')}\nStrong topics: {analytics.get('strong_topics')}"
    )
    try:
        provider, model, text = await generate_completion(
            sys_prompt, user_prompt, db=db, user_id=user_id, feature="cbt_analysis"
        )
        return {
            "available": True,
            "provider": provider,
            "model": model,
            "summary": text.strip(),
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
    except LLMUnavailableError as exc:
        return {
            "available": False,
            "error_code": exc.error_code,
            "notice": str(exc),
        }
