# Project ZENO — System Architecture

## 1. Architecture Style

ZENO is built as a **well-structured Modular Monolith** rather than premature microservices. This provides strong transactional integrity across academic, career, learning, and assessment domains while keeping internal boundaries clean for future extraction if scale demands it.

```
┌────────────────────────────────────────────────────────────────────────┐
│                     Frontend (React + TypeScript + Vite)               │
│  Tailwind CSS · Role-Based Routing · SSE Streaming Client · Dark/Light │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │ HTTPS / REST JSON / SSE
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│                   Backend API Gateway (FastAPI / Python)               │
│  Auth & RBAC · Rate Limiting · Request Validation · Audit Middleware   │
├────────────────────────────────────────────────────────────────────────┤
│                        Modular Domain Services                         │
│  ┌─────────────┐  ┌──────────────┐  ┌──────────────┐  ┌─────────────┐ │
│  │ auth/users  │  │ domains/     │  │ daily_plan/  │  │ mentor/     │ │
│  │ profiles    │  │ career_graph │  │ adaptive     │  │ llm_gateway │ │
│  └─────────────┘  └──────────────┘  └──────────────┘  └─────────────┘ │
│  ┌─────────────┐  ┌──────────────┐  ┌──────────────┐  ┌─────────────┐ │
│  │ academics/  │  │ teacher/     │  │ assessments/ │  │ portfolio/  │ │
│  │ documents   │  │ classrooms   │  │ skill_engine │  │ resume_gen  │ │
│  └─────────────┘  └──────────────┘  └──────────────┘  └─────────────┘ │
│  ┌─────────────┐  ┌──────────────┐  ┌──────────────┐  ┌─────────────┐ │
│  │ news/       │  │ opportunities│  │ network/     │  │ admin/      │ │
│  │ rss_ingest  │  │ intelligence │  │ communities  │  │ audit_logs  │ │
│  └─────────────┘  └──────────────┘  └──────────────┘  └─────────────┘ │
├────────────────────────────────────────────────────────────────────────┤
│         Persistence Layer (SQLAlchemy 2.0 + Alembic Migrations)        │
│   Local Dev: SQLite (WAL mode)  │  Production: PostgreSQL (+ pgvector) │
│   Object Storage: Local Disk (dev, outside web root) / S3 (production) │
└────────────────────────────────────────────────────────────────────────┘
         │                                    │
         ▼                                    ▼
  External LLM APIs                    Legitimate RSS / News APIs
  (OpenAI / Gemini / Anthropic)        (PIB, BBC, MIT Tech Review, etc.)
```

## 2. Backend Module Layout

```
backend/
  app/
    main.py                 # FastAPI factory, CORS, security headers, router wiring
    core/
      config.py             # Environment-driven Settings (Pydantic)
      database.py           # SQLAlchemy engine, session management, SQLite WAL
      security.py           # scrypt hashing, HS256 JWT, refresh tokens, rate limit
      deps.py               # Auth dependencies, RBAC, tenant scoping
      audit.py              # Structured audit log writer
      errors.py             # Uniform error envelope
    models/                 # Normalised SQLAlchemy 2.0 ORM models
    schemas/                # Pydantic v2 request/response DTOs
    services/
      domain_registry.py    # Idempotent education & career knowledge graph seeding
      career_engine.py      # Prerequisite DAG, readiness scoring, draft/review roadmaps
      planner_engine.py     # Adaptive daily learning engine & rollover decisions
      llm_gateway.py        # Provider-independent LLM abstraction (OpenAI/Gemini/Anthropic)
      mentor_tools.py       # Authenticated tool-calling registry with confirmation gates
      document_service.py   # Upload validation, DOCX/TXT/PDF extraction, verification workflow
      assessment_service.py # Grading, skill proficiency update, weakness detection
      resume_service.py     # ATS resume synthesis, DOCX/HTML/Markdown export
      news_service.py       # Real RSS/Atom ingestion, DB cache, honest failure status
      recommendation.py     # Explainable rule + graph + proficiency recommender
    api/
      v1/                   # FastAPI routers grouped by domain
  alembic/                  # Non-destructive database migrations
  tests/                    # pytest acceptance & security test suite
```

## 3. Frontend Layout

```
frontend/
  src/
    main.tsx
    App.tsx                 # Route guards, role-based shell switching, theme provider
    index.css               # Design tokens (light/dark CSS variables)
    api/client.ts           # Typed HTTP + SSE streaming client with token refresh
    contexts/AuthContext.tsx
    contexts/ThemeContext.tsx
    components/
      Layout/               # Role-specific shells (Student, Teacher, Admin, Parent)
      UI/                   # Accessible reusable primitives (Button, Card, Modal, Badge, etc.)
    pages/
      auth/                 # Login, Register, Progressive Onboarding
      student/              # Dashboard, Today, Roadmap, Mentor, Academics, Assessments, Portfolio, News, Opportunities, Network, Settings
      teacher/              # Dashboard, Classrooms, Assignments, Exams, Materials, Analytics
      admin/                # Dashboard, Users, Institutions, Audit Logs
      parent/               # Consent-gated student summary
```

## 4. Key Architectural Decisions

1. **SQLAlchemy Portable Types:** UUID primary keys stored as 36-char strings (`String(36)`), structured payloads as `JSON`, timezone-aware `DateTime(timezone=True)`. Works identically on SQLite (local dev) and PostgreSQL (production).
2. **No Destructive Migrations:** All schema updates go through Alembic revisions; startup checks create missing tables only for fresh databases.
3. **Zero-Config Local Execution:** Local development runs cleanly with Python stdlib `hashlib.scrypt` password hashing, SQLite WAL, and local file storage outside the static root.
4. **Honest External Boundaries:** Missing LLM keys or unreachable news feeds return structured status codes (`503` / `stale_cache`) rather than faking data.
5. **Asynchronous Readiness:** `news_ingest`, `daily_plan_generation`, and `document_processing` are written as stateless service functions callable directly in-process or from a Redis/ARQ/Celery worker in production.
6. **Hardware Acceleration Note (Snapdragon / Local AI):** An optional `ollama` / OpenAI-compatible local endpoint can be configured via `ZENO_LOCAL_LLM_BASE_URL`. No Snapdragon NPU/QNN optimization is claimed until compiled and benchmarked on target Snapdragon hardware.
