# Project ZENO — Product Requirements Document (PRD)

**Product Name:** ZENO — *Your Journey. Your Intelligence. Your Future.*
**Founders:** Omkar & Sonal
**Version:** 1.0.0
**Status:** Active Development (Modular Monolith MVP+)

---

## 1. Product Vision

ZENO is a globally accessible, AI-powered education, personal growth, career intelligence, and professional development ecosystem supporting learners from Class 11 through undergraduate, postgraduate, competitive examinations, professional qualifications, and lifelong career development.

**Central Principle:**
> The individual tells ZENO where they want to go. ZENO helps determine how to get there, what to do today, measures progress, and continuously adapts the journey.

---

## 2. Core Real-World Problems Addressed

1. Lack of clarity on what to study next.
2. Random skill acquisition ignoring prerequisites.
3. Frequent career goal shifts caused by missing pathway visibility.
4. Low awareness of career options across Science, Commerce, Arts, Medical, Defence, Law, and Professional domains.
5. Unstructured competitive examination preparation.
6. Gap between college curricula and industry requirements.
7. Difficulty maintaining study consistency without adaptive pacing.
8. Fragmented academic management tools for teachers.
9. Disorganised records of academic and project achievements.
10. Poor understanding of how to construct verifiable professional profiles and resumes.
11. Difficulty diagnosing conceptual weaknesses versus task completion.
12. Limited access to personalised, context-aware mentorship.
13. Unreliable career and examination information.
14. Inconsistent current-affairs awareness aligned to career goals.
15. Disconnected institutional academic systems.

---

## 3. Target User Roles

| Role | Primary Value Proposition | Isolation Rule |
|---|---|---|
| **Student** | Personalized career roadmap, adaptive daily learning plan, AI mentor, academic records, assessments, portfolio/resume, opportunities, news, networking. | Cannot view other students' private records or modify teacher-verified records. |
| **Teacher** | Classroom management, student invitations, learning materials, assignments, grading, exams, question banks, class performance analytics. | Accesses only students enrolled in assigned classrooms within their institution. |
| **Institution Administrator** | Institution settings, user/role management, teacher assignments, class oversight, institutional analytics, audit logs. | Scoped strictly to their `institution_id` tenant. |
| **Parent / Guardian** | Consent-gated summary of linked student progress, upcoming exams, and learning consistency. | Read-only; requires explicit student/institution consent link. |

---

## 4. Supported Education Domains (Extensible Registry)

All education systems, streams, examinations, skills, and career pathways are stored in a modular **domain registry** (database tables seeded via idempotent registry loaders), never hardcoded solely for engineering:

- **School Education (Class 11 & 12):** CBSE, ICSE, State Boards, IB, Cambridge, Vocational; Science, Commerce, Arts/Humanities streams.
- **Engineering:** CSE, IT, AI/ML, Data Science, ECE, Electrical, Mechanical, Civil, Chemical, Biotechnology.
- **Medical & Allied Health:** NEET, MBBS, BDS, BAMS, BHMS, Nursing, Pharmacy, Physiotherapy, Medical Research.
- **Professional Qualifications:** CA, CMA, CS, CFA, ACCA, CPA.
- **Defence & Government:** NDA, CDS, AFCAT, UPSC Civil Services, State PSC, SSC, Banking.
- **Higher Education:** Bachelor's, Master's, PhD, Research, Scholarships, Fellowships, International Admissions.
- **Working Professionals:** Career transitions, upskilling, reskilling, leadership, interview preparation.

---

## 5. Non-Negotiable Product Integrity Rules

1. No fake AI responses, hardcoded chatbot trees, or simulated LLM output.
2. No fabricated news headlines, deadlines, marks, or opportunities.
3. Task completion never automatically grants skill mastery; demonstrated assessment evidence drives proficiency.
4. Teacher and student interfaces are strictly separated by role-based routing and backend RBAC.
5. Clear provenance labels on all records: `self_reported`, `teacher_submitted`, `institution_verified`, `officially_verified`.
6. Honest error and empty states when external services (LLM APIs, RSS/news feeds) are unconfigured or unreachable.
7. Explicit draft/review confirmation before committing major roadmap or career-goal changes.
8. Browser-level exam integrity logs (fullscreen/tab visibility) are honestly labeled as *basic integrity telemetry*, not cheat-proof proctoring.
