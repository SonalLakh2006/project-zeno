from __future__ import annotations

import re
from collections import deque
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.models.career_models import (
    CareerPathway,
    Competency,
    CompetencyPrerequisite,
    Roadmap,
    RoadmapMilestone,
    StudentGoal,
)
from app.models.core_models import Notification, StudentProfile
from app.models.learning_models import Recommendation, SkillProficiency


def _normalize_text(value: str) -> str:
    """Normalize dots/hyphens so 'D.El.Ed', 'deled', 'B.Ed', 'LL.B' match reliably."""
    cleaned = value.lower().strip()
    compact = re.sub(r"[.\-/]+", "", cleaned)
    spaced = re.sub(r"[.\-/]+", " ", cleaned)
    spaced = re.sub(r"\s+", " ", spaced).strip()
    return f" {cleaned} | {spaced} | {compact} "


HIGH_SIGNAL_ACRONYMS = {
    "ias", "ips", "ifs", "upsc", "ca", "cma", "cs", "cfa", "nda", "cds", "afcat",
    "neet", "mbbs", "bds", "bams", "bhms", "bpt", "bpharm", "clat", "llb", "llm",
    "ai", "ml", "ece", "eee", "vlsi", "bed", "med", "deled", "ntt", "ecce", "itep",
    "ncet", "ctet", "tet", "uptet", "reet", "mahatet", "kartet", "kvs", "nvs",
    "dsssb", "tgt", "pgt", "prt", "mba", "bba", "cat", "gmat", "ssc", "ibps",
    "rbi", "rrb", "iti", "nsqf", "phd", "jrf", "gate", "ielts", "toefl", "gre",
}


def match_pathway_from_text(db: Session, query: str) -> CareerPathway | None:
    """Resolve a free-text ambition like 'I want to do B.Ed' or 'D.El.Ed' to a registered pathway."""
    q = query.lower().strip()
    if not q:
        return None
    direct = db.query(CareerPathway).filter_by(code=q).first()
    if direct:
        return direct

    q_norm = _normalize_text(q)
    q_compact = re.sub(r"[^a-z0-9]+", "", q)

    pathways = db.query(CareerPathway).all()
    best: tuple[int, CareerPathway | None] = (0, None)
    for pw in pathways:
        score = 0
        title_l = pw.title.lower()
        base_title = title_l.split("(")[0].strip()
        if base_title and base_title in q:
            score += 18
        if title_l in q:
            score += 12
        for kw in pw.keywords or []:
            kw_l = kw.lower().strip()
            if not kw_l:
                continue
            kw_compact = re.sub(r"[^a-z0-9]+", "", kw_l)
            matched = bool(re.search(rf"(?<!\w){re.escape(kw_l)}(?!\w)", q_norm))
            if not matched and len(kw_compact) >= 3 and kw_compact in HIGH_SIGNAL_ACRONYMS:
                matched = bool(re.search(rf"(?<!\w){re.escape(kw_compact)}(?!\w)", q_norm)) or (
                    len(kw_compact) >= 4 and kw_compact == q_compact
                )
            if matched:
                if kw_l in HIGH_SIGNAL_ACRONYMS or kw_compact in HIGH_SIGNAL_ACRONYMS:
                    score += 12
                else:
                    score += 5 if len(kw_l) >= 4 else 2
        if pw.domain_code.lower().replace("_", " ") in q_norm:
            score += 2
        if score > best[0]:
            best = (score, pw)
    return best[1]


def get_prerequisite_graph(db: Session, competency_code: str) -> dict:
    """Return upstream prerequisites and downstream dependents for a competency."""
    target = db.query(Competency).filter_by(code=competency_code).first()
    if not target:
        return {"nodes": [], "edges": []}

    comps_by_id = {c.id: c for c in db.query(Competency).all()}
    prereq_rows = db.query(CompetencyPrerequisite).all()

    nodes: dict[str, dict] = {}
    edges: list[dict] = []
    visited = {target.id}
    queue = deque([target.id])

    while queue:
        cid = queue.popleft()
        c = comps_by_id.get(cid)
        if not c:
            continue
        nodes[c.code] = {
            "code": c.code,
            "name": c.name,
            "category": c.category,
            "difficulty": c.difficulty,
            "estimated_hours": c.estimated_hours,
        }
        for row in prereq_rows:
            if row.competency_id == cid:
                p = comps_by_id.get(row.prerequisite_id)
                if p:
                    edges.append({"from": p.code, "to": c.code, "strength": row.strength})
                    if p.id not in visited:
                        visited.add(p.id)
                        queue.append(p.id)
    return {"root": competency_code, "nodes": list(nodes.values()), "edges": edges}


def compute_readiness(db: Session, student_id: str, pathway: CareerPathway) -> tuple[int, list[str]]:
    """Compute honest readiness score (0..100) from evidence-backed proficiencies and missing prereqs."""
    all_codes: list[str] = []
    for stage in pathway.stages:
        for code in stage.competency_codes or []:
            if code not in all_codes:
                all_codes.append(code)
    if not all_codes:
        return 0, []

    profs = {
        p.competency_code: p
        for p in db.query(SkillProficiency).filter_by(student_id=student_id).all()
    }
    total = 0.0
    missing: list[str] = []
    for code in all_codes:
        prof = profs.get(code)
        if prof and prof.evidence_count > 0:
            total += prof.proficiency_score
            if prof.proficiency_score < 60:
                missing.append(code)
        else:
            missing.append(code)
    return int(round(total / len(all_codes))), missing


def generate_draft_roadmap(
    db: Session,
    student_id: str,
    pathway: CareerPathway,
    current_position: str = "",
) -> Roadmap:
    """Create a DRAFT roadmap for review, including an impact diff if switching from an active goal."""
    profile = db.query(StudentProfile).filter_by(user_id=student_id).first()
    if not current_position and profile:
        parts = [p for p in [profile.current_year_or_class, profile.stream_or_department, profile.board_or_university] if p]
        current_position = " · ".join(parts) or profile.education_level or "Starting learner"

    readiness, missing_codes = compute_readiness(db, student_id, pathway)
    active_rm = db.query(Roadmap).filter_by(student_id=student_id, status="active").first()

    # Build impact diff if switching careers
    comp_map = {c.code: c for c in db.query(Competency).all()}
    prereq_rows = db.query(CompetencyPrerequisite).all()
    comp_id_to_code = {c.id: c.code for c in comp_map.values()}
    prereqs_by_code: dict[str, list[str]] = {}
    for row in prereq_rows:
        target_code = comp_id_to_code.get(row.competency_id)
        prereq_code = comp_id_to_code.get(row.prerequisite_id)
        if target_code and prereq_code:
            prereqs_by_code.setdefault(target_code, []).append(prereq_code)

    new_codes = {code for s in pathway.stages for code in (s.competency_codes or [])}
    change_summary: dict = {
        "is_goal_switch": bool(active_rm and active_rm.pathway_code != pathway.code),
        "previous_roadmap_title": active_rm.title if active_rm else None,
        "previous_pathway_code": active_rm.pathway_code if active_rm else None,
        "new_competencies_count": len(new_codes),
        "missing_competencies": missing_codes,
        "reusable_competencies": [],
        "dropped_competencies": [],
    }
    if active_rm and active_rm.pathway_code != pathway.code:
        old_codes = {m.competency_code for m in active_rm.milestones if m.competency_code}
        change_summary["reusable_competencies"] = sorted(old_codes & new_codes)
        change_summary["dropped_competencies"] = sorted(old_codes - new_codes)

    total_weeks = sum(s.estimated_weeks for s in pathway.stages) or 24
    # Replace prior unapproved draft for same student so drafts stay tidy
    db.query(Roadmap).filter_by(student_id=student_id, status="draft").delete()

    roadmap = Roadmap(
        student_id=student_id,
        pathway_code=pathway.code,
        title=f"{pathway.title} Roadmap",
        current_position=current_position,
        readiness_score=readiness,
        status="draft",
        change_summary=change_summary,
        estimated_total_weeks=total_weeks,
    )
    db.add(roadmap)
    db.flush()

    cursor_date = date.today()
    for stage in pathway.stages:
        sort_idx = 1
        stage_end = cursor_date + timedelta(weeks=stage.estimated_weeks)
        for code in stage.competency_codes or []:
            comp = comp_map.get(code)
            if not comp:
                continue
            db.add(
                RoadmapMilestone(
                    roadmap_id=roadmap.id,
                    stage_order=stage.stage_order,
                    stage_title=stage.title,
                    sort_order=sort_idx,
                    title=comp.name,
                    description=comp.description,
                    competency_code=comp.code,
                    milestone_type="learning",
                    status="not_started",
                    estimated_hours=comp.estimated_hours,
                    due_date=stage_end,
                    prerequisites=prereqs_by_code.get(code, []),
                    resources=comp.resources or [],
                )
            )
            sort_idx += 1

        for proj in stage.projects or []:
            db.add(
                RoadmapMilestone(
                    roadmap_id=roadmap.id,
                    stage_order=stage.stage_order,
                    stage_title=stage.title,
                    sort_order=sort_idx,
                    title=f"Project: {proj}",
                    description=f"Hands-on artifact to validate stage {stage.stage_order} mastery.",
                    milestone_type="project",
                    status="not_started",
                    estimated_hours=8,
                    due_date=stage_end,
                )
            )
            sort_idx += 1

        for exam in stage.exams or []:
            db.add(
                RoadmapMilestone(
                    roadmap_id=roadmap.id,
                    stage_order=stage.stage_order,
                    stage_title=stage.title,
                    sort_order=sort_idx,
                    title=f"Exam / Checkpoint: {exam}",
                    description=f"Stage {stage.stage_order} formal assessment or official exam milestone.",
                    milestone_type="exam",
                    status="not_started",
                    estimated_hours=4,
                    due_date=stage_end,
                )
            )
            sort_idx += 1

        cursor_date = stage_end

    db.commit()
    db.refresh(roadmap)
    return roadmap


def activate_roadmap(db: Session, student_id: str, roadmap_id: str) -> Roadmap | None:
    """Commit a draft roadmap as active, archiving any previous active roadmap & updating goal."""
    draft = db.query(Roadmap).filter_by(id=roadmap_id, student_id=student_id).first()
    if not draft:
        return None
    if draft.status == "active":
        return draft

    # Archive previous active roadmaps & goals (preserving history, never deleting!)
    db.query(Roadmap).filter(
        Roadmap.student_id == student_id, Roadmap.status == "active", Roadmap.id != draft.id
    ).update({"status": "archived"})
    db.query(StudentGoal).filter(
        StudentGoal.student_id == student_id, StudentGoal.status == "active"
    ).update({"status": "archived"})

    pathway = db.query(CareerPathway).filter_by(code=draft.pathway_code).first()
    goal = StudentGoal(
        student_id=student_id,
        pathway_code=draft.pathway_code,
        target_title=pathway.title if pathway else draft.title,
        country=pathway.country if pathway else "Global",
        status="active",
        target_date=date.today() + timedelta(weeks=draft.estimated_total_weeks),
    )
    db.add(goal)
    db.flush()

    draft.status = "active"
    draft.goal_id = goal.id

    profile = db.query(StudentProfile).filter_by(user_id=student_id).first()
    if profile and pathway:
        profile.career_ambition = pathway.title
        profile.domain_code = pathway.domain_code

    db.add(
        Notification(
            user_id=student_id,
            category="plan",
            title="Roadmap activated",
            body=f"Your active goal is now {goal.target_title}. Today's adaptive plan will align with its prerequisites.",
            link_url="/roadmap",
        )
    )
    # Create an explainable kickoff recommendation
    db.add(
        Recommendation(
            student_id=student_id,
            category="roadmap",
            observation=f"You activated the {goal.target_title} pathway (current readiness: {draft.readiness_score}%).",
            why_it_matters="Starting with baseline diagnostics ensures ZENO prioritizes real gaps instead of subjects you already know.",
            suggested_action="Complete one diagnostic assessment for your Stage 1 competency to calibrate proficiency.",
            action_payload={"route": "/assessments"},
        )
    )

    db.commit()
    db.refresh(draft)
    return draft
