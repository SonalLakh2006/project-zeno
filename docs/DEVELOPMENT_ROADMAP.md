# Project ZENO — Development Roadmap

Development proceeds in 10 independently testable phases inside the modular monolith. Every phase preserves prior functionality and uses non-destructive migrations.

| Phase | Scope | Core Deliverable | Status |
|---|---|---|---|
| **Phase 1** | Foundation, Auth & Role Separation | FastAPI core, SQLAlchemy models, `scrypt` + JWT + refresh auth, RBAC, progressive onboarding, role-specific UI shells, theme system | Building |
| **Phase 2** | Education-Domain Registry & Career Intelligence | Modular registry (School 11–12, Engineering, Medical, Professional, Defence/Govt, Higher Ed, Working Profs), prerequisite DAG, readiness scoring, draft/review roadmaps | Building |
| **Phase 3** | Adaptive Daily Learning Engine | Personalized daily plan generation, exam/academic deadline integration, rollover reasoning (carry forward / split / reschedule / reduce difficulty / reinforce prereq), spaced repetition | Building |
| **Phase 4** | AI Mentor, LLM Gateway & Persistent Memory | Provider-independent OpenAI/Gemini/Anthropic/Local gateway, SSE streaming, dynamic context retrieval, persistent reviewable memories, controlled tool calling, honest 503 error state | Building |
| **Phase 5** | Academic Management & Teacher Portal | Student academic records, document upload + extraction + verification workflow, Teacher classrooms, invite codes, learning materials, assignments, grading, timed exams with integrity logs | Building |
| **Phase 6** | Assessments & Skill Intelligence | Diagnostic, subject, and skill tests, automatic grading, evidence-backed `skill_proficiencies`, repeated weakness detection feeding back into daily planner | Building |
| **Phase 7** | Professional Portfolio & Resume Generation | Auto-tracked verified vs self-reported items, ATS resume builder, multiple templates, real downloadable HTML/PDF-print, DOCX, and Markdown exports | Building |
| **Phase 8** | News & Opportunity Intelligence | Real RSS/Atom ingestion with DB caching, original source attribution, honest offline/stale fallback, verified global opportunities engine with eligibility & deadlines | Building |
| **Phase 9** | ZENO Network & Messaging | Connections, private messaging, study/project communities, posts, blocking, moderation reports, minor safeguards | Building |
| **Phase 10** | Security, QA & Deployment Readiness | Comprehensive automated test suite (all 12 acceptance scenarios), Docker Compose (PostgreSQL + pgvector + Redis), CI workflow, security headers, audit logs, production build verification | Building |
