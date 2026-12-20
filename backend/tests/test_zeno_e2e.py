"""Comprehensive End-to-End Acceptance Tests for Project ZENO.

Covers all 12 critical acceptance scenarios from Part 23 plus RBAC & security checks.
Runs against an isolated temporary SQLite database.
"""
from __future__ import annotations

import io
import os
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

# Isolate database & storage before importing app modules
TMP_DIR = Path(tempfile.mkdtemp(prefix="zeno_test_"))
os.environ["ZENO_DATABASE_URL"] = f"sqlite:///{(TMP_DIR / 'test_zeno.db').as_posix()}"
os.environ["ZENO_STORAGE_DIR"] = str(TMP_DIR / "storage")
os.environ["ZENO_JWT_SECRET"] = "test-secret-for-automated-suite-only-0123456789"
# Explicitly clear LLM keys to test honest 503 unavailability
for k in ("OPENAI_API_KEY", "GEMINI_API_KEY", "ANTHROPIC_API_KEY", "ZENO_LOCAL_LLM_BASE_URL"):
    os.environ[k] = ""

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _register(client: TestClient, email: str, role: str = "student", name: str = "Test User", age: int = 20, inst: str = "") -> dict:
    r = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "full_name": name,
            "role": role,
            "country": "India",
            "age": age,
            "institution_name": inst,
            "accept_terms": True,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_health_endpoint(client: TestClient):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "ok"
    assert data["database_connected"] is True
    assert data["llm_available"] is False


def test_scenario_1_class_11_doctor_pathway(client: TestClient):
    reg = _register(client, "aarav11@zeno.test", role="student", name="Aarav Sharma", age=16)
    hdr = _auth_header(reg["access_token"])
    assert reg["user"]["is_minor"] is True

    # Onboarding
    onb = client.put(
        "/api/v1/auth/onboarding/student",
        headers=hdr,
        json={
            "education_level": "class_11",
            "board_or_university": "CBSE",
            "current_year_or_class": "Class 11",
            "stream_or_department": "Science (PCB)",
            "domain_code": "medical",
            "subjects": ["Biology", "Physics", "Chemistry"],
            "career_ambition": "I want to become a doctor",
            "daily_study_minutes": 120,
            "visibility": "community",  # should be downgraded for minor safeguard
        },
    )
    assert onb.status_code == 200
    assert onb.json()["profile"]["visibility"] != "community"

    # Draft roadmap from natural language
    draft = client.post("/api/v1/careers/roadmaps/draft", headers=hdr, json={"query": "I want to become a doctor"})
    assert draft.status_code == 200
    d = draft.json()
    assert d["pathway_code"] == "doctor_mbbs_india"
    assert any("NEET" in ex for ex in d["required_exams"])
    assert d["status"] == "draft"

    # Activate draft
    act = client.post(f"/api/v1/careers/roadmaps/{d['id']}/activate", headers=hdr)
    assert act.status_code == 200
    assert act.json()["status"] == "active"

    # First-day adaptive plan generated
    plan = client.get("/api/v1/planner/today", headers=hdr)
    assert plan.status_code == 200
    assert len(plan.json()["tasks"]) >= 2


def test_scenario_2_btech_ai_engineer_and_prereq_graph(client: TestClient):
    reg = _register(client, "maya.btech@zeno.test", role="student", name="Maya Nair", age=20, inst="Zeno Tech College")
    hdr = _auth_header(reg["access_token"])

    draft = client.post("/api/v1/careers/roadmaps/draft", headers=hdr, json={"query": "I want to become an AI engineer"})
    assert draft.status_code == 200
    rm = draft.json()
    assert rm["pathway_code"] == "ai_engineer"
    assert rm["milestones"][0]["stage_order"] == 1
    assert any(m["competency_code"] == "python_core" for m in rm["milestones"])

    # Check explicit prerequisite graph
    g = client.get("/api/v1/careers/competencies/ai_engineering/graph")
    assert g.status_code == 200
    edges = [(e["from"], e["to"]) for e in g.json()["edges"]]
    assert ("deep_learning", "ai_engineering") in edges
    assert ("ml_foundations", "deep_learning") in edges
    assert ("python_core", "ml_foundations") in edges

    client.post(f"/api/v1/careers/roadmaps/{rm['id']}/activate", headers=hdr)


def test_scenario_3_adaptive_rollover_no_blind_duplication(client: TestClient):
    login = client.post("/api/v1/auth/login", json={"email": "maya.btech@zeno.test", "password": "StrongPassword123!"})
    hdr = _auth_header(login.json()["access_token"])

    today_plan = client.get("/api/v1/planner/today", headers=hdr).json()
    assert len(today_plan["tasks"]) >= 2
    first_task = today_plan["tasks"][0]
    # Mark first task difficult
    p = client.patch(
        f"/api/v1/planner/tasks/{first_task['id']}",
        headers=hdr,
        json={"status": "difficult", "incompletion_reason": "Recursion confused me"},
    )
    assert p.status_code == 200

    # Generate tomorrow's plan -> should adapt instead of blindly duplicating
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    tmr = client.post("/api/v1/planner/generate", headers=hdr, json={"plan_date": tomorrow, "force_regenerate": True})
    assert tmr.status_code == 200
    t_data = tmr.json()
    assert t_data["generation_metadata"]["adapted_from_incomplete"] >= 1
    assert any(t["adaptation_action"] in {"reduced_difficulty", "split_smaller", "carried_forward"} for t in t_data["tasks"])


def test_scenario_4_poor_assessment_triggers_weakness_remediation(client: TestClient):
    login = client.post("/api/v1/auth/login", json={"email": "maya.btech@zeno.test", "password": "StrongPassword123!"})
    hdr = _auth_header(login.json()["access_token"])

    assessments = client.get("/api/v1/assessments").json()
    py_a = next(a for a in assessments if a["code"] == "diag_python_core")
    # Submit all wrong answers deliberately (option 3 or 0 where wrong)
    wrong = {q["id"]: 3 if q["id"] != "q4" else 0 for q in py_a["questions"]}
    res = client.post(f"/api/v1/assessments/{py_a['id']}/attempt", headers=hdr, json={"answers": wrong})
    assert res.status_code == 200
    assert res.json()["score_percent"] < 60
    assert len(res.json()["weak_topics"]) > 0

    # Verify explainable recommendation created
    recs = client.get("/api/v1/planner/recommendations", headers=hdr).json()
    assert any("Python" in r["observation"] for r in recs)

    # Verify regenerated plan includes targeted remediation
    plan = client.post("/api/v1/planner/generate", headers=hdr, json={"force_regenerate": True}).json()
    assert plan["generation_metadata"]["remediation_added"] >= 1


def test_scenario_5_teacher_classroom_material_and_grading(client: TestClient):
    t_reg = _register(client, "prof.rao@zeno.test", role="teacher", name="Prof. Rao", age=38, inst="Zeno Tech College")
    t_hdr = _auth_header(t_reg["access_token"])

    cls = client.post(
        "/api/v1/teacher/classrooms",
        headers=t_hdr,
        json={"name": "DBMS Sem 4", "subject": "Database Management", "grade_or_semester": "Sem 4"},
    )
    assert cls.status_code == 201
    cid = cls.json()["id"]
    invite = cls.json()["invite_code"]

    # Upload learning material file
    up = client.post(
        f"/api/v1/teacher/classrooms/{cid}/materials",
        headers=t_hdr,
        data={"title": "SQL Joins Notes", "unit": "Unit 2", "topic": "Joins", "material_type": "txt"},
        files={"file": ("sql_joins.txt", io.BytesIO(b"INNER JOIN and LEFT JOIN guide"), "text/plain")},
    )
    assert up.status_code == 201
    assert up.json()["document_id"] is not None

    # Student joins, submits assignment, teacher grades -> teacher_submitted provenance
    s_login = client.post("/api/v1/auth/login", json={"email": "maya.btech@zeno.test", "password": "StrongPassword123!"})
    s_hdr = _auth_header(s_login.json()["access_token"])
    assert client.post("/api/v1/teacher/classrooms/join", headers=s_hdr, json={"invite_code": invite}).status_code == 200

    asg = client.post(
        f"/api/v1/teacher/classrooms/{cid}/assignments",
        headers=t_hdr,
        json={"title": "SQL Practice 1", "max_marks": 20},
    ).json()
    sub = client.post(
        f"/api/v1/teacher/assignments/{asg['id']}/submit",
        headers=s_hdr,
        json={"content": "SELECT * FROM a LEFT JOIN b ON a.id = b.a_id;"},
    ).json()
    graded = client.post(
        f"/api/v1/teacher/submissions/{sub['id']}/grade",
        headers=t_hdr,
        json={"marks_awarded": 18, "feedback": "Clean join query."},
    )
    assert graded.status_code == 200
    assert graded.json()["provenance"] == "teacher_submitted"

    # Student CANNOT delete teacher-submitted record
    recs = client.get("/api/v1/academics/records", headers=s_hdr).json()
    t_rec = next(r for r in recs if r["provenance"] == "teacher_submitted")
    del_resp = client.delete(f"/api/v1/academics/records/{t_rec['id']}", headers=s_hdr)
    assert del_resp.status_code == 403


def test_scenario_6_student_marksheet_upload_and_verify(client: TestClient):
    s_login = client.post("/api/v1/auth/login", json={"email": "maya.btech@zeno.test", "password": "StrongPassword123!"})
    s_hdr = _auth_header(s_login.json()["access_token"])

    sample = b"Semester 3 Transcript\nData Structures: 86/100\nDBMS: 91/100\nCGPA: 8.85"
    up = client.post(
        "/api/v1/academics/documents/upload",
        headers=s_hdr,
        data={"doc_type": "marksheet"},
        files={"file": ("sem3_marksheet.txt", io.BytesIO(sample), "text/plain")},
    )
    assert up.status_code == 201
    doc = up.json()
    assert doc["extraction_status"] == "extracted"
    assert doc["verification_status"] == "pending_verification"
    assert "detected_gpa" in doc["extracted_fields"]

    # Confirm verification
    ver = client.post(
        f"/api/v1/academics/documents/{doc['id']}/verify",
        headers=s_hdr,
        json={"approve": True, "subject_name": "Data Structures", "title": "Sem 3 DS", "score": 86, "max_score": 100},
    )
    assert ver.status_code == 200
    assert ver.json()["verification_status"] == "verified"
    assert ver.json()["academic_record_id"] is not None


def test_scenarios_7_and_8_mentor_honest_503_when_unconfigured(client: TestClient):
    s_login = client.post("/api/v1/auth/login", json={"email": "maya.btech@zeno.test", "password": "StrongPassword123!"})
    s_hdr = _auth_header(s_login.json()["access_token"])

    st = client.get("/api/v1/mentor/status").json()
    assert st["available"] is False

    conv = client.post("/api/v1/mentor/conversations", headers=s_hdr, json={"title": "Test"}).json()
    resp = client.post(
        f"/api/v1/mentor/conversations/{conv['id']}/messages",
        headers=s_hdr,
        json={"content": "Explain quantum tunneling simply."},
    )
    # Must return honest 503 — NEVER a fake hardcoded response!
    assert resp.status_code == 503
    assert "OPENAI_API_KEY" in resp.json()["detail"]


def test_scenario_9_cross_student_access_denied(client: TestClient):
    s1 = _register(client, "alice.priv@zeno.test", role="student", name="Alice")
    s2 = _register(client, "bob.priv@zeno.test", role="student", name="Bob")
    r = client.get(f"/api/v1/academics/students/{s1['user']['id']}/records", headers=_auth_header(s2["access_token"]))
    assert r.status_code == 403


def test_scenario_10_portfolio_project_and_resume_exports(client: TestClient):
    s_login = client.post("/api/v1/auth/login", json={"email": "maya.btech@zeno.test", "password": "StrongPassword123!"})
    s_hdr = _auth_header(s_login.json()["access_token"])

    item = client.post(
        "/api/v1/portfolio/items",
        headers=s_hdr,
        json={
            "item_type": "project",
            "title": "Adaptive Study CLI",
            "organization": "Personal",
            "description": "Built a spaced-repetition planner in Python and SQLite.",
            "skills": ["Python", "SQL"],
        },
    )
    assert item.status_code == 201
    item_id = item.json()["id"]

    res = client.post(
        "/api/v1/portfolio/resumes/generate",
        headers=s_hdr,
        json={"title": "Maya AI Resume", "included_item_ids": [item_id], "approve": True},
    )
    assert res.status_code == 201
    rid = res.json()["id"]

    md = client.get(f"/api/v1/portfolio/resumes/{rid}/export?format=md", headers=s_hdr)
    assert md.status_code == 200
    assert "Adaptive Study CLI" in md.text

    docx = client.get(f"/api/v1/portfolio/resumes/{rid}/export?format=docx", headers=s_hdr)
    assert docx.status_code == 200
    assert docx.content[:2] == b"PK"  # Valid OOXML zip archive


def test_scenario_11_news_honest_unavailable_without_internet(client: TestClient):
    news = client.get("/api/v1/intel/news")
    assert news.status_code == 200
    assert news.json()["source_status"] in {"unavailable", "stale_cache", "live"}


def test_scenario_12_career_goal_switch_draft_preserves_active(client: TestClient):
    s_login = client.post("/api/v1/auth/login", json={"email": "maya.btech@zeno.test", "password": "StrongPassword123!"})
    s_hdr = _auth_header(s_login.json()["access_token"])

    # Draft switch to IAS Officer
    draft = client.post("/api/v1/careers/roadmaps/draft", headers=s_hdr, json={"query": "IAS officer"}).json()
    assert draft["pathway_code"] == "ias_upsc"
    assert draft["change_summary"]["is_goal_switch"] is True
    assert draft["change_summary"]["previous_pathway_code"] == "ai_engineer"

    # Existing active roadmap MUST remain ai_engineer until approved!
    state = client.get("/api/v1/careers/roadmaps/active", headers=s_hdr).json()
    assert state["active"]["pathway_code"] == "ai_engineer"
    assert state["draft"]["pathway_code"] == "ias_upsc"


# =====================================================================
# GLOBAL EDUCATION COVERAGE & SMART OPPORTUNITY INTELLIGENCE TESTS
# =====================================================================

def test_universal_education_domains_and_teacher_education_coverage(client: TestClient):
    domains = client.get("/api/v1/careers/domains").json()
    codes = {d["code"] for d in domains}
    required_domains = {
        "school",
        "arts_humanities",
        "science",
        "commerce",
        "engineering",
        "medical",
        "teacher_education",
        "law",
        "management",
        "professional",
        "defence_govt",
        "higher_ed",
        "vocational",
        "international",
    }
    assert required_domains.issubset(codes), f"Missing domains: {required_domains - codes}"

    # Verify School covers Classes 1-12 & international equivalents
    school = next(d for d in domains if d["code"] == "school")
    sys_codes = {s["code"] for s in school["systems"]}
    assert {"cbse", "icse", "state_board", "ib", "cambridge", "us_k12_ap", "uk_gcse"}.issubset(sys_codes)

    # Verify Teacher Education covers NTT, D.El.Ed, B.Ed, M.Ed, ITEP & Special Ed
    te = next(d for d in domains if d["code"] == "teacher_education")
    te_sys = {s["code"] for s in te["systems"]}
    assert {"ntt_ecce", "deled_india", "bed_india", "med_india", "itep_ncte", "special_ed_rci", "global_teaching"}.issubset(te_sys)

    # Verify domain-specific assessments exist for Teacher Education, Medical Allied, Law & Management
    assessments = client.get("/api/v1/assessments").json()
    a_codes = {a["code"] for a in assessments}
    assert {"diag_cdp_bed_deled", "diag_ntt_ecce", "diag_med_research", "diag_nursing_clinical", "diag_legal_reasoning", "diag_mgmt_aptitude"}.issubset(a_codes)


def test_bed_onboarding_and_roadmap_no_engineering_leakage(client: TestClient):
    reg = _register(client, "priya.bed@zeno.test", role="student", name="Priya Verma", age=23, inst="State College of Education")
    hdr = _auth_header(reg["access_token"])

    onb = client.put(
        "/api/v1/auth/onboarding/student",
        headers=hdr,
        json={
            "education_level": "bed_med_itep",
            "board_or_university": "NCTE / State University",
            "current_year_or_class": "B.Ed Year 1",
            "stream_or_department": "Science & Math Pedagogy",
            "domain_code": "teacher_education",
            "subjects": ["Educational Psychology", "Curriculum Design", "Inclusive Education"],
            "career_ambition": "I want to complete B.Ed and become a high school teacher",
            "exam_targets": ["CTET", "KVS TGT"],
            "daily_study_minutes": 120,
        },
    )
    assert onb.status_code == 200
    assert onb.json()["profile"]["domain_code"] == "teacher_education"

    # Pre-roadmap daily plan MUST reflect teacher education, NEVER engineering!
    pre_plan = client.get("/api/v1/planner/today", headers=hdr).json()
    titles = " ".join(t["title"].lower() for t in pre_plan["tasks"])
    assert "python" not in titles and "dsa" not in titles and "sql" not in titles

    # Natural language draft for B.Ed (punctuated!)
    draft = client.post("/api/v1/careers/roadmaps/draft", headers=hdr, json={"query": "B.Ed secondary teacher"})
    assert draft.status_code == 200
    d = draft.json()
    assert d["pathway_code"] == "bed_secondary_teacher"
    assert any("CTET" in ex for ex in d["required_exams"])
    ms_codes = {m["competency_code"] for m in d["milestones"] if m["competency_code"]}
    assert "child_dev_pedagogy" in ms_codes
    assert "curriculum_lesson_design" in ms_codes
    assert "microteaching_internship" in ms_codes
    assert "python_core" not in ms_codes

    # Activate B.Ed roadmap and verify regenerated plan aligns strictly with pedagogy
    act = client.post(f"/api/v1/careers/roadmaps/{d['id']}/activate", headers=hdr)
    assert act.status_code == 200
    post_plan = client.post("/api/v1/planner/generate", headers=hdr, json={"force_regenerate": True}).json()
    post_titles = " ".join(t["title"].lower() for t in post_plan["tasks"])
    assert "python" not in post_titles and "machine learning" not in post_titles
    assert any(k in post_titles for k in ("pedagogy", "psychology", "curriculum", "micro-teaching", "education"))

    # Verify B.Ed prerequisite graph is genuinely structured
    g = client.get("/api/v1/careers/competencies/microteaching_internship/graph").json()
    edges = {(e["from"], e["to"]) for e in g["edges"]}
    assert ("curriculum_lesson_design", "microteaching_internship") in edges
    assert ("child_dev_pedagogy", "curriculum_lesson_design") in edges

    # Take CTET/B.Ed CDP diagnostic assessment
    cdp_list = client.get("/api/v1/assessments?domain=teacher_education").json()
    cdp = next(a for a in cdp_list if a["code"] == "diag_cdp_bed_deled")
    attempt = client.post(
        f"/api/v1/assessments/{cdp['id']}/attempt",
        headers=hdr,
        json={"answers": {"q1": 1, "q2": 1, "q3": 3, "q4": 1}},
    )
    assert attempt.status_code == 200
    assert attempt.json()["score_percent"] == 100.0


def test_deled_ntt_med_itep_onboarding_and_roadmaps(client: TestClient):
    reg = _register(client, "rohan.deled@zeno.test", role="student", name="Rohan Das", age=20, inst="DIET Institute")
    hdr = _auth_header(reg["access_token"])

    onb = client.put(
        "/api/v1/auth/onboarding/student",
        headers=hdr,
        json={
            "education_level": "diploma_deled_ntt",
            "board_or_university": "SCERT / NCTE",
            "stream_or_department": "D.El.Ed Year 1",
            "domain_code": "teacher_education",
            "career_ambition": "D.El.Ed primary teacher",
            "exam_targets": ["CTET Paper I", "UPTET"],
            "daily_study_minutes": 90,
        },
    )
    assert onb.status_code == 200

    # Test D.El.Ed punctuated match
    d_deled = client.post("/api/v1/careers/roadmaps/draft", headers=hdr, json={"query": "D.El.Ed primary teacher"})
    assert d_deled.status_code == 200
    assert d_deled.json()["pathway_code"] == "deled_primary_teacher"
    assert any("FLN" in m["title"] or "Literacy" in m["title"] for m in d_deled.json()["milestones"])

    # Verify no engineering tasks leaked
    ms_codes = {m["competency_code"] for m in d_deled.json()["milestones"] if m["competency_code"]}
    assert "python_core" not in ms_codes and "dsa_core" not in ms_codes

    # Verify NTT, M.Ed, and ITEP resolve accurately too
    assert client.post("/api/v1/careers/roadmaps/draft", headers=hdr, json={"query": "NTT nursery teacher"}).json()["pathway_code"] == "ntt_ecce_educator"
    assert client.post("/api/v1/careers/roadmaps/draft", headers=hdr, json={"query": "M.Ed education leadership"}).json()["pathway_code"] == "med_education_leader"
    assert client.post("/api/v1/careers/roadmaps/draft", headers=hdr, json={"query": "4-year ITEP NCET"}).json()["pathway_code"] == "itep_integrated_educator"


def test_smart_opportunity_intelligence_and_rbac(client: TestClient):
    # Ensure categories cover all required types
    cats = client.get("/api/v1/opportunities/categories").json()
    cat_codes = {c["code"] for c in cats["categories"]}
    for needed in ("hackathon", "scholarship", "internship", "competition", "workshop", "college_event", "conference", "research", "exam", "govt_recruitment", "admission"):
        assert needed in cat_codes

    # Login student (Priya B.Ed) and teacher (Prof. Rao)
    s_tok = client.post("/api/v1/auth/login", json={"email": "priya.bed@zeno.test", "password": "StrongPassword123!"}).json()["access_token"]
    s_hdr = _auth_header(s_tok)
    t_reg = _register(client, "dr.meera@zeno.test", role="teacher", name="Dr. Meera Iyer", age=41, inst="State College of Education")
    t_hdr = _auth_header(t_reg["access_token"])

    # 1. Student MUST NOT publish opportunities (strict RBAC 403)
    forbidden = client.post(
        "/api/v1/opportunities",
        headers=s_hdr,
        json={
            "title": "Fake Student Hackathon",
            "organization": "Unauthorized",
            "opportunity_type": "hackathon",
            "official_url": "https://example.edu/fake-event",
        },
    )
    assert forbidden.status_code == 403

    # 2. Teacher rejects invalid URL scheme
    bad_url = client.post(
        "/api/v1/opportunities",
        headers=t_hdr,
        json={
            "title": "Bad Link Event",
            "organization": "State College",
            "opportunity_type": "college_event",
            "official_url": "javascript:alert(1)",
        },
    )
    assert bad_url.status_code == 400

    # 3. Teacher publishes a real dated college event / pedagogy workshop
    deadline_dt = (date.today() + timedelta(days=5)).isoformat()
    event_dt = (date.today() + timedelta(days=12)).isoformat()
    pub = client.post(
        "/api/v1/opportunities",
        headers=t_hdr,
        json={
            "title": "National Pedagogy & Micro-Teaching Colloquium",
            "organization": "State College of Education",
            "opportunity_type": "college_event",
            "country": "India",
            "domain_tags": ["teacher_education"],
            "education_levels": ["bed_med_itep", "diploma_deled_ntt"],
            "description": "Campus colloquium on inclusive lesson planning and formative assessment.",
            "eligibility": "B.Ed, D.El.Ed, M.Ed, and ITEP students.",
            "location_or_mode": "Hybrid / Main Auditorium",
            "application_deadline": deadline_dt,
            "event_date": event_dt,
            "official_url": "https://example.edu/pedagogy-colloquium-2026",
            "notify_enrolled_students": False,
        },
    )
    assert pub.status_code == 201, pub.text
    opp_id = pub.json()["id"]
    assert pub.json()["source_type"] == "teacher"
    assert pub.json()["verification_status"] == "teacher_published"

    # 4. Another teacher CANNOT delete Dr. Meera's opportunity
    other_t = client.post("/api/v1/auth/login", json={"email": "prof.rao@zeno.test", "password": "StrongPassword123!"}).json()["access_token"]
    assert client.delete(f"/api/v1/opportunities/{opp_id}", headers=_auth_header(other_t)).status_code == 403

    # 5. Student discovers personalized opportunities (CTET & Colloquium should rank high for B.Ed!)
    disc = client.get("/api/v1/opportunities?domain=teacher_education", headers=s_hdr).json()
    assert disc["total"] >= 3
    titles = [o["title"] for o in disc["opportunities"]]
    assert "National Pedagogy & Micro-Teaching Colloquium" in titles
    assert any("CTET" in t for t in titles)
    colloq = next(o for o in disc["opportunities"] if o["id"] == opp_id)
    assert colloq["relevance_score"] >= 50

    # 6. Student bookmarks, tracks application, enables reminder & syncs calendar
    assert client.post(f"/api/v1/opportunities/{opp_id}/bookmark", headers=s_hdr).json()["bookmarked"] is True
    app_res = client.put(
        f"/api/v1/opportunities/{opp_id}/application",
        headers=s_hdr,
        json={
            "status": "preparing",
            "next_step": "Prepare 5-minute inclusive lesson plan",
            "notes": "Bring college ID",
            "reminder_enabled": True,
            "reminder_days_before": 7,
            "sync_to_calendar": True,
        },
    )
    assert app_res.status_code == 200
    assert app_res.json()["application"]["status"] == "preparing"

    # 7. Tracked dashboard, deadline reminders & notification sync
    tracked = client.get("/api/v1/opportunities/my/tracked", headers=s_hdr).json()
    assert len(tracked["bookmarked"]) == 1
    assert tracked["counts"]["preparing"] == 1

    rems = client.get("/api/v1/opportunities/reminders?days_ahead=14", headers=s_hdr).json()
    assert any(r["opportunity_id"] == opp_id and r["urgency"] == "urgent" for r in rems["reminders"])

    sync_res = client.post("/api/v1/opportunities/reminders/sync?days_ahead=14", headers=s_hdr).json()
    assert sync_res["notifications_created"] >= 1

    # 8. Unified calendar & valid RFC 5545 .ics export
    cal = client.get("/api/v1/opportunities/calendar", headers=s_hdr).json()
    assert any(ev["opportunity_id"] == opp_id and ev["event_date"] == deadline_dt for ev in cal["events"])

    ics = client.get("/api/v1/opportunities/calendar/export.ics", headers=s_hdr)
    assert ics.status_code == 200
    assert "BEGIN:VCALENDAR" in ics.text
    assert "BEGIN:VEVENT" in ics.text
    assert "National Pedagogy & Micro-Teaching Colloquium" in ics.text

    # 9. Honest discovery refresh check
    refresh = client.post("/api/v1/opportunities/discover/refresh", headers=s_hdr).json()
    assert refresh["source_status"] == "verified_registry"
    assert refresh["institution_published"] >= 1

    # 10. Teacher CAN clean up their own published opportunity; student gets 403 on official delete
    assert client.delete(f"/api/v1/opportunities/{opp_id}", headers=s_hdr).status_code == 403
    assert client.delete(f"/api/v1/opportunities/{opp_id}", headers=t_hdr).status_code == 200


def test_non_destructive_legacy_sqlite_migration():
    """Verify ensure_schema_migrations adds new columns to an old opportunities table without losing rows."""
    import sqlite3
    from sqlalchemy import create_engine
    from app.core.database import ensure_schema_migrations

    legacy_db = TMP_DIR / "legacy_preserve.db"
    conn = sqlite3.connect(legacy_db)
    conn.execute(
        """
        CREATE TABLE opportunities (
            id VARCHAR(36) PRIMARY KEY,
            title VARCHAR(220) NOT NULL,
            organization VARCHAR(180) NOT NULL,
            opportunity_type VARCHAR(40) NOT NULL,
            country VARCHAR(80) DEFAULT 'India',
            domain_tags TEXT DEFAULT '[]',
            eligibility TEXT DEFAULT '',
            required_qualifications TEXT DEFAULT '',
            benefits TEXT DEFAULT '',
            deadline_note VARCHAR(150) DEFAULT '',
            official_url VARCHAR(500) UNIQUE NOT NULL,
            source_name VARCHAR(150) DEFAULT '',
            last_verified_date VARCHAR(30) DEFAULT '',
            created_at TEXT,
            updated_at TEXT
        )
        """
    )
    conn.execute(
        "INSERT INTO opportunities (id, title, organization, opportunity_type, official_url) VALUES (?, ?, ?, ?, ?)",
        ("legacy-1", "Legacy Verified Portal", "Gov Org", "scholarship", "https://legacy.example.gov/"),
    )
    conn.commit()
    conn.close()

    eng = create_engine(f"sqlite:///{legacy_db.as_posix()}")
    ensure_schema_migrations(eng)

    conn = sqlite3.connect(legacy_db)
    row = conn.execute("SELECT id, title, source_type, verification_status, status FROM opportunities WHERE id='legacy-1'").fetchone()
    conn.close()
    assert row is not None
    assert row[1] == "Legacy Verified Portal"
    assert row[2] == "official_portal"
    assert row[3] == "verified_portal"
    assert row[4] == "active"


# =====================================================================
# PHASES 1–4 PRODUCTION VERIFICATION TESTS
# =====================================================================

def test_zeno_id_search_messaging_and_communities(client: TestClient):
    u1 = _register(client, "omkar.net@zeno.test", role="student", name="Omkar Joshi", age=21, inst="Pune Tech")
    u2 = _register(client, "sonal.net@zeno.test", role="student", name="Sonal Kulkarni", age=21, inst="Pune Tech")
    h1 = _auth_header(u1["access_token"])
    h2 = _auth_header(u2["access_token"])

    assert u1["user"]["zeno_id"].startswith("ZENO-OMKAR-")
    assert u2["user"]["zeno_id"].startswith("ZENO-SONAL-")
    assert u1["user"]["zeno_id"] != u2["user"]["zeno_id"]

    # Search by unique ZENO ID
    found = client.get(f"/api/v1/network/directory?q={u2['user']['zeno_id']}", headers=h1).json()
    assert len(found) == 1 and found[0]["id"] == u2["user"]["id"]

    # Connection lifecycle + duplicate prevention
    c1 = client.post("/api/v1/network/connections/request", headers=h1, json={"addressee_id": u2["user"]["id"], "note": "AI hackathon"}).json()
    c_dup = client.post("/api/v1/network/connections/request", headers=h1, json={"addressee_id": u2["user"]["id"]}).json()
    assert c1["id"] == c_dup["id"]
    assert client.patch(f"/api/v1/network/connections/{c1['id']}", headers=h2, json={"status": "accepted"}).status_code == 200

    # Messaging + read receipt + search + delete
    msg = client.post("/api/v1/network/messages", headers=h1, json={"recipient_id": u2["user"]["id"], "body": "Ready for the SIH hackathon?"})
    assert msg.status_code == 201
    assert len(client.get(f"/api/v1/network/messages/{u1['user']['id']}?q=SIH", headers=h2).json()) == 1
    assert client.post(f"/api/v1/network/messages/{u1['user']['id']}/read", headers=h2).json()["marked_read"] >= 1

    # User-created community + poll + comment + leave
    comm = client.post(
        "/api/v1/network/communities",
        headers=h1,
        json={"name": "AI Hackathon Builders", "category": "hackathon", "description": "Find teammates for global hackathons.", "rules": "Be respectful."},
    )
    assert comm.status_code == 201
    cid = comm.json()["id"]
    assert client.post(f"/api/v1/network/communities/{cid}/join", headers=h2).status_code == 200

    poll = client.post(
        f"/api/v1/network/communities/{cid}/posts",
        headers=h1,
        json={
            "post_type": "poll",
            "title": "Next weekend sprint topic?",
            "body": "Vote for our study sprint.",
            "poll_options": ["RAG Systems", "SQL Mastery"],
        },
    ).json()
    vote = client.post(f"/api/v1/network/posts/{poll['id']}/vote", headers=h2, json={"option_index": 0}).json()
    assert vote["poll_tally"][0]["votes"] == 1

    cm = client.post(f"/api/v1/network/posts/{poll['id']}/comments", headers=h2, json={"body": "Count me in!"}).json()
    assert cm["body"] == "Count me in!"
    assert len(client.get(f"/api/v1/network/posts/{poll['id']}/comments", headers=h1).json()) == 1
    assert client.delete(f"/api/v1/network/communities/{cid}/leave", headers=h2).json()["joined"] is False


def test_question_bank_50q_timed_exam_and_integrity(client: TestClient):
    t = _register(client, "exam.prof@zeno.test", role="teacher", name="Exam Prof", age=40, inst="Zeno Academy")
    s = _register(client, "exam.stud@zeno.test", role="student", name="Exam Student", age=19, inst="Zeno Academy")
    th, sh = _auth_header(t["access_token"]), _auth_header(s["access_token"])

    # Create classroom and enroll student
    cls = client.post("/api/v1/teacher/classrooms", headers=th, json={"name": "CS Timed", "subject": "Computer Science"}).json()
    client.post("/api/v1/teacher/classrooms/join", headers=sh, json={"invite_code": cls["invite_code"]})

    # Import 50 questions into reusable Question Bank
    bulk = [
        {
            "subject": "Computer Science",
            "topic": f"Topic {i % 5}",
            "difficulty": "hard" if i % 3 == 0 else "medium",
            "question_type": "mcq",
            "prompt": f"Question {i + 1}: What is {i} + 1?",
            "options": [str(i), str(i + 1), str(i + 2), str(i + 3)],
            "correct_answer": 1,
            "marks": 2.0,
        }
        for i in range(50)
    ]
    imp = client.post("/api/v1/exams/question-bank/import", headers=th, json={"questions": bulk})
    assert imp.status_code == 201 and imp.json()["imported_count"] == 50

    q_ids = [q["id"] for q in client.get("/api/v1/exams/question-bank", headers=th).json()]
    assert len(q_ids) == 50

    # Student cannot access teacher question bank
    assert client.get("/api/v1/exams/question-bank", headers=sh).status_code == 403

    # Create 50-question timed exam
    ex = client.post(
        "/api/v1/exams",
        headers=th,
        json={
            "classroom_id": cls["id"],
            "title": "50-Question CS Mastery Test",
            "subject": "Computer Science",
            "duration_minutes": 60,
            "negative_marking": 0.5,
            "max_violations": 3,
            "auto_submit_on_limit": False,
            "question_ids": q_ids,
        },
    )
    assert ex.status_code == 201 and ex.json()["question_count"] == 50
    eid = ex.json()["id"]

    # Student starts exam -> server-authoritative timer; refresh preserves expires_at
    st1 = client.post(f"/api/v1/exams/{eid}/start", headers=sh, json={"acknowledged_integrity": True}).json()
    st2 = client.post(f"/api/v1/exams/{eid}/start", headers=sh, json={"acknowledged_integrity": True}).json()
    assert st1["attempt_id"] == st2["attempt_id"]
    assert st1["expires_at"] == st2["expires_at"]
    assert len(st1["questions"]) == 50

    # Autosave 25 correct answers
    ans = {q["id"]: 1 for q in st1["questions"][:25]}
    save = client.patch(f"/api/v1/exams/attempts/{st1['attempt_id']}/answers", headers=sh, json={"answers": ans})
    assert save.status_code == 200 and save.json()["saved_count"] == 25

    # Log browser integrity violation
    v1 = client.post(f"/api/v1/exams/attempts/{st1['attempt_id']}/integrity", headers=sh, json={"event_type": "tab_hidden"}).json()
    assert v1["violation_count"] == 1 and v1["policy_action"] == "warning"

    # Submit and verify analytics + teacher results
    sub = client.post(f"/api/v1/exams/attempts/{st1['attempt_id']}/submit", headers=sh).json()
    assert sub["correct_count"] == 25
    assert sub["unanswered_count"] == 25
    assert sub["percentage"] == 50.0
    assert "topic_wise" in sub["analytics"]

    tres = client.get(f"/api/v1/exams/{eid}/results", headers=th).json()
    assert tres["attempts_count"] == 1 and tres["flagged_attempts"] == 1


def test_mentor_attachments_rename_and_portfolio_verified_sync(client: TestClient):
    login = client.post("/api/v1/auth/login", json={"email": "priya.bed@zeno.test", "password": "StrongPassword123!"}).json()
    hdr = _auth_header(login["access_token"])

    # Conversation rename + attachment
    conv = client.post("/api/v1/mentor/conversations", headers=hdr, json={"title": "Temp"}).json()
    assert client.patch(f"/api/v1/mentor/conversations/{conv['id']}", headers=hdr, json={"title": "B.Ed Lesson Notes"}).json()["title"] == "B.Ed Lesson Notes"
    att = client.post(
        f"/api/v1/mentor/conversations/{conv['id']}/attachments",
        headers=hdr,
        files={"file": ("pedagogy_notes.txt", io.BytesIO(b"Vygotsky ZPD scaffolding notes"), "text/plain")},
    )
    assert att.status_code == 201 and att.json()["extraction_status"] == "extracted"
    assert client.delete(f"/api/v1/mentor/conversations/{conv['id']}/attachments/{att.json()['id']}", headers=hdr).status_code == 200

    # Portfolio sync-verified pulls Priya's 100% CDP assessment!
    sync = client.post("/api/v1/portfolio/sync-verified", headers=hdr).json()
    assert sync["added_count"] >= 1
    items = client.get("/api/v1/portfolio/items", headers=hdr).json()
    assert any(i["provenance"] == "assessment_verified" for i in items)

    # Generate teaching resume template
    res = client.post("/api/v1/portfolio/resumes/generate", headers=hdr, json={"title": "Priya Teaching CV", "template": "teaching", "approve": True})
    assert res.status_code == 201 and res.json()["template"] == "teaching"

    # Notifications mark-all-read
    assert client.post("/api/v1/notifications/mark-all-read", headers=hdr).status_code == 200


# =====================================================================
# PROFESSIONAL CBT EXAMINATION SYSTEM TESTS (PHASES 1–11)
# =====================================================================

def test_cbt_self_assessment_modes_recovery_palette_and_analytics(client: TestClient):
    # Modes preset check
    modes = client.get("/api/v1/exams/modes").json()
    counts = [m["question_count"] for m in modes["modes"]]
    assert counts == [10, 20, 50, 75, 100]

    # Register two students to verify strict privacy isolation
    s1 = _register(client, "cbt.aarav@zeno.test", role="student", name="CBT Aarav", age=20)
    s2 = _register(client, "cbt.other@zeno.test", role="student", name="CBT Other", age=20)
    h1, h2 = _auth_header(s1["access_token"]), _auth_header(s2["access_token"])

    # Onboarding Python student
    client.put(
        "/api/v1/auth/onboarding/student",
        headers=h1,
        json={"education_level": "undergraduate", "domain_code": "engineering", "subjects": ["Python", "SQL"], "career_ambition": "AI Engineer"},
    )

    # Seed verified bank with 50 distinct Python questions via a teacher
    t = _register(client, "cbt.bankteacher@zeno.test", role="teacher", name="Bank Prof", age=39)
    th = _auth_header(t["access_token"])
    bulk = [
        {
            "domain_code": "engineering",
            "subject": "Python",
            "topic": ["Loops", "Functions", "Lists", "Dictionaries", "Recursion"][i % 5],
            "difficulty": "hard" if i % 4 == 0 else "medium",
            "question_type": "multi_select" if i % 10 == 0 else ("true_false" if i % 7 == 0 else "mcq"),
            "prompt": f"CBT Verified Python Item #{i + 1}: Analyze behavior for index {i}?",
            "options": ["True", "False"] if i % 7 == 0 else [f"Opt A-{i}", f"Opt B-{i}", f"Opt C-{i}", f"Opt D-{i}"],
            "correct_answer": [0, 1] if i % 10 == 0 else (0 if i % 7 == 0 else 1),
            "explanation": f"Explanation for item {i + 1}.",
            "marks": 1.0,
        }
        for i in range(50)
    ]
    assert client.post("/api/v1/exams/question-bank/import", headers=th, json={"questions": bulk}).status_code == 201

    # Student generates a 50-question, 30-minute self-assessment (AI disabled in test env -> honest verified_bank source)
    gen = client.post(
        "/api/v1/exams/self/generate",
        headers=h1,
        json={
            "subject": "Python",
            "topics": ["Loops", "Functions", "Lists", "Dictionaries"],
            "difficulty": "moderate_to_difficult",
            "exam_format": "mixed",
            "mode_label": "standard",
            "question_count": 50,
            "duration_minutes": 30,
            "security_mode": "strict",
            "use_ai": False,
        },
    )
    assert gen.status_code == 201, gen.text
    gdata = gen.json()
    assert gdata["question_count"] == 50
    assert gdata["duration_minutes"] == 30
    assert gdata["question_source"] == "verified_bank"
    eid = gdata["id"]

    # Another student CANNOT access Aarav's self-assessment
    assert client.get(f"/api/v1/exams/self/{eid}", headers=h2).status_code == 404

    # Start exam -> server-authoritative 30-minute timer
    sess1 = client.post(f"/api/v1/exams/self/{eid}/start", headers=h1, json={"acknowledged_integrity": True}).json()
    assert sess1["status"] == "in_progress"
    assert 1700 <= sess1["remaining_seconds"] <= 1805
    aid = sess1["attempt_id"]

    # Autosave answers, visited IDs, marked-for-review, and per-question time
    qs = sess1["questions"]
    save_patch = {
        "answers": {qs[0]["id"]: 1, qs[1]["id"]: 1, qs[2]["id"]: 0},
        "visited_ids": [qs[0]["id"], qs[1]["id"], qs[2]["id"], qs[3]["id"]],
        "marked_for_review_ids": [qs[2]["id"], qs[3]["id"]],
        "question_times": {qs[0]["id"]: 18, qs[1]["id"]: 22},
        "current_question_index": 3,
    }
    sv = client.patch(f"/api/v1/exams/self/attempts/{aid}/state", headers=h1, json=save_patch)
    assert sv.status_code == 200 and sv.json()["saved_count"] == 3

    # Simulate browser refresh -> expires_at MUST stay identical and saved answers restored!
    sess2 = client.post(f"/api/v1/exams/self/{eid}/start", headers=h1, json={"acknowledged_integrity": True}).json()
    assert sess2["attempt_id"] == aid
    assert sess2["expires_at"] == sess1["expires_at"]
    assert sess2["refresh_count"] >= 1
    assert len(sess2["answers"]) == 3
    assert len(sess2["marked_for_review_ids"]) == 2
    assert sess2["current_question_index"] == 3

    # Browser security violation logging (warning -> final_warning)
    v1 = client.post(f"/api/v1/exams/self/attempts/{aid}/integrity", headers=h1, json={"event_type": "tab_hidden", "details": "Switched tab"}).json()
    assert v1["violation_count"] == 1 and v1["policy_action"] == "warning"
    v2 = client.post(f"/api/v1/exams/self/attempts/{aid}/integrity", headers=h1, json={"event_type": "fullscreen_exit", "details": "ESC pressed"}).json()
    assert v2["violation_count"] == 2 and v2["policy_action"] == "final_warning"

    # Manual submit before 3rd strike -> verifies full analytics & topic ledger
    sub = client.post(f"/api/v1/exams/self/attempts/{aid}/submit", headers=h1).json()
    assert sub["status"] == "submitted"
    assert sub["violation_count"] == 2
    assert sub["unanswered_count"] == 47
    assert "topic_wise" in sub["analytics"]
    assert "difficulty_wise" in sub["analytics"]
    assert "accuracy_percent" in sub["analytics"]

    # Recommendations endpoint picks up tested topic performance
    recs = client.get("/api/v1/exams/self/recommendations", headers=h1).json()
    assert isinstance(recs["recommended"], list)


def test_cbt_auto_submit_on_expiry_and_teacher_publish_csv_descriptive(client: TestClient):
    from datetime import datetime, timedelta, timezone
    from app.core.database import SessionLocal
    from app.models.ecosystem_models import ExamAttempt

    t = _register(client, "cbt.evalteacher@zeno.test", role="teacher", name="Eval Prof", age=42)
    s = _register(client, "cbt.evalstud@zeno.test", role="student", name="Eval Student", age=20)
    th, sh = _auth_header(t["access_token"]), _auth_header(s["access_token"])

    cls = client.post("/api/v1/teacher/classrooms", headers=th, json={"name": "CBT Eval Class", "subject": "Pedagogy"}).json()
    client.post("/api/v1/teacher/classrooms/join", headers=sh, json={"invite_code": cls["invite_code"]})

    # Teacher creates exam with 1 MCQ + 1 short_answer, results UNPUBLISHED initially
    ex = client.post(
        "/api/v1/exams",
        headers=th,
        json={
            "classroom_id": cls["id"],
            "title": "B.Ed Mixed CBT Exam",
            "subject": "Pedagogy",
            "duration_minutes": 10,
            "results_published": False,
            "show_explanations": True,
            "auto_submit_on_limit": True,
            "max_violations": 3,
            "inline_questions": [
                {"prompt": "Who proposed ZPD?", "question_type": "mcq", "topic": "Vygotsky", "options": ["Piaget", "Vygotsky", "Skinner", "Bruner"], "correct_answer": 1, "marks": 5},
                {"prompt": "Explain scaffolding briefly.", "question_type": "short_answer", "topic": "Scaffolding", "marks": 5},
            ],
        },
    ).json()
    eid = ex["id"]

    sess = client.post(f"/api/v1/exams/{eid}/start", headers=sh, json={"acknowledged_integrity": True}).json()
    aid = sess["attempt_id"]
    q_mcq = next(q for q in sess["questions"] if q["question_type"] == "mcq")
    q_sa = next(q for q in sess["questions"] if q["question_type"] == "short_answer")
    client.patch(f"/api/v1/exams/attempts/{aid}/state", headers=sh, json={"answers": {q_mcq["id"]: 1, q_sa["id"]: "Guided support within ZPD."}})

    # Simulate server clock expiry -> next state patch MUST auto-submit!
    db = SessionLocal()
    try:
        att = db.get(ExamAttempt, aid)
        att.expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
        db.commit()
    finally:
        db.close()

    expired_resp = client.patch(f"/api/v1/exams/attempts/{aid}/state", headers=sh, json={"answers": {}})
    assert expired_resp.json()["status"] == "auto_submitted"

    # Student CANNOT see scores while results_published=False
    hidden = client.get(f"/api/v1/exams/attempts/{aid}/result", headers=sh).json()
    assert hidden["results_published"] is False and "score" not in hidden

    # Teacher evaluates descriptive answer & publishes results
    ev = client.post(
        f"/api/v1/exams/attempts/{aid}/evaluate",
        headers=th,
        json={"manual_scores": {q_sa["id"]: 4.0}, "teacher_feedback": "Clear concise answer."},
    ).json()
    assert ev["score"] == 9.0 and ev["percentage"] == 90.0

    assert client.post(f"/api/v1/exams/{eid}/publish-results?published=true", headers=th).json()["results_published"] is True
    visible = client.get(f"/api/v1/exams/attempts/{aid}/result", headers=sh).json()
    assert visible["results_published"] is True and visible["score"] == 9.0

    # Violation log & CSV report export
    assert client.get(f"/api/v1/exams/{eid}/attempts/{aid}/violations", headers=th).status_code == 200
    csv_resp = client.get(f"/api/v1/exams/{eid}/report.csv", headers=th)
    assert csv_resp.status_code == 200 and "Eval Student" in csv_resp.text and "90.0" in csv_resp.text
