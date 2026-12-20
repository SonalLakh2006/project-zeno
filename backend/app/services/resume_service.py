"""ATS-friendly Resume Synthesizer with genuine HTML (print-to-PDF), Markdown, JSON, and OOXML DOCX export.

Strictly sources facts from authenticated database records; never fabricates experience.
Clearly differentiates verified vs self-reported entries.
"""
from __future__ import annotations

import html
import io
import zipfile
from xml.sax.saxutils import escape as xml_escape

from sqlalchemy.orm import Session

from app.models.core_models import EducationHistory, StudentProfile, User
from app.models.ecosystem_models import PortfolioItem
from app.models.learning_models import SkillProficiency


def build_resume_snapshot(
    db: Session,
    user: User,
    *,
    summary: str = "",
    included_item_ids: list[str] | None = None,
) -> dict:
    profile = db.query(StudentProfile).filter_by(user_id=user.id).first()
    edu = db.query(EducationHistory).filter_by(user_id=user.id).all()
    items_q = db.query(PortfolioItem).filter_by(student_id=user.id)
    if included_item_ids:
        items_q = items_q.filter(PortfolioItem.id.in_(included_item_ids))
    items = items_q.order_by(PortfolioItem.created_at.desc()).all()
    profs = (
        db.query(SkillProficiency)
        .filter(SkillProficiency.student_id == user.id, SkillProficiency.evidence_count > 0)
        .order_by(SkillProficiency.proficiency_score.desc())
        .all()
    )

    skills_verified = [
        {"name": p.competency_name or p.competency_code, "level": p.level, "score": int(p.proficiency_score), "provenance": "assessment_verified"}
        for p in profs
    ]
    skills_reported = [
        {"name": s, "level": "self_reported", "provenance": "self_reported"}
        for s in (profile.existing_skills if profile else [])
        if s.lower() not in {x["name"].lower() for x in skills_verified}
    ]

    education_entries = [
        {
            "institution": e.institution_name,
            "degree": e.degree_or_level,
            "field": e.field_of_study,
            "board": e.board_or_university,
            "period": f"{e.start_year} – {e.end_year}".strip(" –"),
            "grade": e.grade_or_score,
            "provenance": e.provenance,
        }
        for e in edu
    ]
    if not education_entries and profile and (profile.institution_name or profile.education_level):
        education_entries.append({
            "institution": profile.institution_name or profile.board_or_university or "Current Institution",
            "degree": f"{profile.education_level} {profile.current_year_or_class}".strip(),
            "field": profile.stream_or_department,
            "board": profile.board_or_university,
            "period": "Present",
            "grade": profile.previous_performance,
            "provenance": "self_reported",
        })

    return {
        "header": {
            "full_name": user.full_name,
            "zeno_id": user.zeno_id or "",
            "email": user.email,
            "country": user.country,
            "city": user.city or "",
            "headline": (profile.headline if profile else "") or (profile.career_ambition if profile else ""),
            "github_url": profile.github_url if profile else "",
            "linkedin_url": profile.linkedin_url if profile else "",
            "portfolio_url": profile.portfolio_url if profile else "",
        },
        "summary": summary or (profile.bio if profile else "") or "",
        "education": education_entries,
        "skills_verified": skills_verified,
        "skills_self_reported": skills_reported,
        "items": [
            {
                "id": it.id,
                "type": it.item_type,
                "title": it.title,
                "organization": it.organization,
                "description": it.description,
                "skills": it.skills or [],
                "url": it.url,
                "period": f"{it.start_date} – {it.end_date}".strip(" –"),
                "provenance": it.provenance,
                "verification_status": it.verification_status,
            }
            for it in items
        ],
    }


def render_resume_markdown(snapshot: dict) -> str:
    h = snapshot["header"]
    lines = [f"# {h['full_name']}"]
    meta = [x for x in [h.get("headline"), h.get("email"), h.get("country"), h.get("github_url"), h.get("linkedin_url")] if x]
    if meta:
        lines.append(" | ".join(meta))
    if snapshot.get("summary"):
        lines.extend(["", "## Summary", snapshot["summary"]])
    if snapshot.get("education"):
        lines.extend(["", "## Education"])
        for e in snapshot["education"]:
            lines.append(f"- **{e['degree']}** — {e['institution']} ({e['period']}) {'· ' + e['grade'] if e.get('grade') else ''} [{e['provenance']}]")
    if snapshot.get("skills_verified") or snapshot.get("skills_self_reported"):
        lines.extend(["", "## Skills"])
        if snapshot.get("skills_verified"):
            lines.append("- **Assessment-Verified:** " + ", ".join(f"{s['name']} ({s['score']}%)" for s in snapshot["skills_verified"]))
        if snapshot.get("skills_self_reported"):
            lines.append("- **Self-Reported:** " + ", ".join(s["name"] for s in snapshot["skills_self_reported"]))
    grouped: dict[str, list[dict]] = {}
    for it in snapshot.get("items", []):
        grouped.setdefault(it["type"], []).append(it)
    for grp, rows in grouped.items():
        lines.extend(["", f"## {grp.replace('_', ' ').title()}s"])
        for it in rows:
            lines.append(f"### {it['title']}" + (f" — {it['organization']}" if it.get("organization") else ""))
            if it.get("period"):
                lines.append(f"*{it['period']}* · Provenance: `{it['provenance']}`")
            if it.get("description"):
                lines.append(it["description"])
            if it.get("url"):
                lines.append(f"Link: {it['url']}")
    return "\n".join(lines) + "\n"


def render_resume_html(snapshot: dict) -> str:
    h = snapshot["header"]
    esc = html.escape
    links = " · ".join(
        esc(x) for x in [h.get("email"), h.get("country"), h.get("github_url"), h.get("linkedin_url")] if x
    )
    edu_html = "".join(
        f"<li><strong>{esc(e['degree'])}</strong> — {esc(e['institution'])} "
        f"<span class='meta'>({esc(e['period'])}) {esc(e.get('grade') or '')} [{esc(e['provenance'])}]</span></li>"
        for e in snapshot.get("education", [])
    )
    v_skills = ", ".join(f"{esc(s['name'])} ({s['score']}%)" for s in snapshot.get("skills_verified", []))
    s_skills = ", ".join(esc(s["name"]) for s in snapshot.get("skills_self_reported", []))
    items_html = ""
    for it in snapshot.get("items", []):
        items_html += (
            f"<div class='item'><div class='row'><strong>{esc(it['title'])}</strong>"
            f"<span>{esc(it.get('period') or '')}</span></div>"
            f"<div class='meta'>{esc(it['type'].title())} · {esc(it.get('organization') or '')} · {esc(it['provenance'])}</div>"
            f"<p>{esc(it.get('description') or '')}</p></div>"
        )
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{esc(h['full_name'])} — Resume</title>
<style>
  body {{ font-family: 'Segoe UI', Arial, sans-serif; color: #111827; max-width: 820px; margin: 32px auto; padding: 0 24px; line-height: 1.5; }}
  h1 {{ margin: 0 0 4px; font-size: 26px; letter-spacing: -0.02em; }}
  h2 {{ font-size: 13px; text-transform: uppercase; letter-spacing: 0.08em; border-bottom: 1px solid #d1d5db; padding-bottom: 4px; margin: 22px 0 10px; color: #1f2937; }}
  .meta {{ font-size: 12px; color: #4b5563; }}
  .row {{ display: flex; justify-content: space-between; }}
  .item {{ margin-bottom: 12px; }}
  p {{ margin: 4px 0; font-size: 13px; }}
  ul {{ margin: 4px 0; padding-left: 18px; font-size: 13px; }}
  @media print {{ body {{ margin: 0; padding: 12px; }} }}
</style></head><body>
<h1>{esc(h['full_name'])}</h1>
<div class='meta'>{esc(h.get('headline') or '')}</div>
<div class='meta'>{links}</div>
{f"<h2>Summary</h2><p>{esc(snapshot['summary'])}</p>" if snapshot.get('summary') else ""}
{f"<h2>Education</h2><ul>{edu_html}</ul>" if edu_html else ""}
{(f"<h2>Skills</h2>" + (f"<p><strong>Assessment-Verified:</strong> {v_skills}</p>" if v_skills else "") + (f"<p><strong>Self-Reported:</strong> {s_skills}</p>" if s_skills else "")) if (v_skills or s_skills) else ""}
{f"<h2>Projects, Achievements & Experience</h2>{items_html}" if items_html else ""}
<p class='meta' style='margin-top:28px'>Generated by ZENO from database records. Provenance tags distinguish assessment-verified and self-reported entries.</p>
</body></html>"""


def render_resume_docx(snapshot: dict) -> bytes:
    """Create a valid minimal OOXML .docx resume using pure Python stdlib."""
    md_lines = render_resume_markdown(snapshot).splitlines()
    paras = []
    for line in md_lines:
        clean = line.lstrip("#").strip() if line.startswith("#") else line
        is_heading = line.startswith("#")
        text = xml_escape(clean)
        if is_heading:
            paras.append(f'<w:p><w:r><w:rPr><w:b/><w:sz w:val="26"/></w:rPr><w:t xml:space="preserve">{text}</w:t></w:r></w:p>')
        else:
            paras.append(f'<w:p><w:r><w:rPr><w:sz w:val="21"/></w:rPr><w:t xml:space="preserve">{text}</w:t></w:r></w:p>')

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f'<w:body>{"".join(paras)}<w:sectPr/></w:body></w:document>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '</Types>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '</Relationships>'
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", document_xml)
    return buf.getvalue()
