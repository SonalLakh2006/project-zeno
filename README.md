# PROJECT ZENO

**Global Education, AI Guidance, Adaptive Learning, Assessments, Opportunity Intelligence & Professional Networking Ecosystem**

*Founders: Omkar Girmal Hattali & Sonal Santosh Lakhotiya*

> **Project Status:** Local hackathon-ready implementation (Phase 3.2). Tested locally on Windows with SQLite, automated pytest suites (`49` tests), TypeScript checks, Vite production builds, and loopback RESP2 Redis protocol tests. External production infrastructure (PostgreSQL 16, live Redis 7 container, SMTP provider, HTTPS/TLS reverse proxy, and live browser E2E suite) is prepared but **not yet verified in a deployed production environment**.

---

## 1. Overview & Problem Statement

Students, teachers, and institutions juggle disconnected tools for academic planning, career exploration, exam preparation, scholarship/hackathon tracking, current affairs, and professional networking. As a result:

- Non-engineering pathways (e.g., B.Ed, D.El.Ed, NTT, Medical, Arts, Commerce, Law, Defence) frequently receive generic or mismatched career advice.
- Students miss deadlines for scholarships, competitive exams, hackathons, and admissions due to scattered portals.
- Assessments often lack timed CBT interfaces, session recovery, and topic-level diagnostic feedback connected back to daily study plans.
- Credentials and achievements stay fragmented rather than feeding verified portfolios and resumes.

## 2. Proposed Solution

ZENO unifies these workflows in a single role-separated web ecosystem built with **FastAPI**, **SQLAlchemy**, **React 18**, **TypeScript**, **Tailwind CSS**, and **Vite**:

- **Universal Education Coverage:** 15 education domains, 43 education systems, 67 competencies, 50 prerequisite links, and 32 career pathways spanning School (Classes 1–12 & global equivalents), Arts/Commerce/Science, Engineering, Medical, Teacher Education (NTT, D.El.Ed, B.Ed, M.Ed, ITEP), Law, Management, Vocational, Defence/Government Exams, Research, and International studies.
- **Personalised AI Mentor:** Provider-independent LLM gateway (`Google Gemini`, `OpenAI`, `Anthropic`, or OpenAI-compatible local endpoints like Ollama) with SSE streaming, persistent conversations, editable long-term memory, and document context. Never fabricates responses when providers are unavailable.
- **Adaptive Daily Planner:** Converts active roadmaps and assessment weaknesses into daily missions with intelligent rollover.
- **CBT Examination Centre:** Student Self-Assessment Centre (`10/20/50/75/100`-question modes) and Teacher Examination Management (question bank, AI draft review, server-authoritative countdown timer, session recovery, integrity event logging, descriptive evaluation, CSV export).
- **Smart Opportunity Intelligence:** 31 verified official portal listings + teacher/admin publishing, application status tracking, ascending deadline calendar, and `.ics` export.
- **News & Current Affairs:** Live RSS aggregation (when internet access is available) with bookmarks, source attribution, XML/DTD hardening, and optional domain-tailored AI explanations.
- **ZENO Network, Portfolio & Resume Builder:** Unique `ZENO IDs`, global search, consent-gated connections, blocking, private direct messages, communities with polls/comments, verified portfolio sync, and printable resume exports.

## 3. Target Users & Separate Portals

| Role | Workspace Capabilities |
| --- | --- |
| **Student** | Onboarding, dashboard, daily mission, career roadmap, AI Mentor, academics, CBT self-assessments, opportunities/calendar, news, portfolio/resumes, ZENO Network, optional MFA, privacy/DPDP controls. |
| **Teacher** | Classroom management, materials/assignments, grading, question bank, AI draft question review, scheduled CBT exams, descriptive evaluation, CSV reports, opportunity publishing. |
| **Admin** | Tenant-scoped institution overview, user directory, audit logs, immediate user session revocation (`POST /api/v1/admin/users/{id}/revoke-sessions`). |
| **Parent** | Consent-gated read-only progress visibility linked via student approval. |

## 4. Technology Stack

- **Backend:** Python, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic (installed), `httpx`, `pypdf`, stdlib `scrypt` password hashing, stdlib RFC 6238 TOTP MFA, stdlib RESP2 Redis client, stdlib SMTP email service.
- **Frontend:** React 18, TypeScript 5.7, Vite 6, Tailwind CSS 3, React Router 6, `lucide-react`.
- **Database:** SQLite (local WAL mode with safe additive migrations) · PostgreSQL 16 + `pgvector` configured in `docker-compose.yml` for production.
- **Caching / Rate Limiting / Revocation:** Redis 7 (`redis:7-alpine` in `docker-compose.yml`) with explicit thread-safe in-memory development fallback.
- **AI Gateway:** Google Gemini (`gemini-3.5-flash-lite` + fallbacks via `x-goog-api-key` header), OpenAI, Anthropic, or OpenAI-compatible local LLM.

## 5. Security Architecture Highlights

- **Cookie-based Auth:** `HttpOnly`, `SameSite=Lax` (configurable; `SameSite=None` strictly requires `Secure`), `Path`-scoped JWT access (`zeno_access_token`) and refresh (`zeno_refresh_token`) cookies; zero auth tokens stored in `localStorage`. `X-Zeno-Client: web` omits raw JWTs from JSON bodies while keeping Bearer compatibility for API clients.
- **CSRF Protection:** Double-submit `zeno_csrf_token` cookie + `X-CSRF-Token` header + `Origin` validation on all cookie-authenticated unsafe methods (`POST`/`PUT`/`PATCH`/`DELETE`).
- **Immediate Session Revocation:** Refresh-token rotation with `family_id` reuse detection, single-flight concurrency coalescing (frontend + backend), atomic conditional DB updates, and **TTL-aligned JWT `jti` + user-wide revocation** (Redis-backed when configured; thread-safe in-memory fallback locally).
- **Optional TOTP MFA:** Pure-stdlib RFC 6238 TOTP (`±1` step tolerance, replay prevention via `mfa_last_step`) + 8 SHA-256 hashed single-use recovery codes.
- **Password Recovery:** Enumeration-safe generic `200`, CSPRNG single-use expiring hashed tokens, background SMTP delivery (`BackgroundTasks`) with retry.
- **Security Headers & CSP:** `Content-Security-Policy` (`script-src 'self'`, no `unsafe-eval`), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `Cache-Control: no-store` on `/api/v1/auth/*`, and production-only `Strict-Transport-Security` — applied consistently to error responses including early `403` CSRF rejections.
- **Additional Protections:** Admin self-registration blocked by default, SQLAlchemy parameterised queries, RSS XML DTD/ENTITY rejection + 5 MB cap, CSV formula injection neutralization, upload extension validation, secret redaction across AI error paths, and DPDP-style consent/export/deletion endpoints.

## 6. Project Directory Structure

```text
zeno/
├── backend/
│   ├── app/
│   │   ├── api/v1/        # auth, academics, assessments, careers, ecosystem, exams, mentor, opportunities, planner, portfolio, teacher
│   │   ├── core/          # config, database, deps, security, rate_limiter, totp, audit
│   │   ├── models/        # core_models, career_models, learning_models, ecosystem_models
│   │   ├── services/      # llm_gateway, cbt_engine, domain_registry, career_engine, planner_engine, news_service, email_service, document_service, resume_service
│   │   └── main.py
│   ├── tests/             # test_zeno_e2e, test_security_audit, test_security_phase2, test_redis_integration, test_security_phase32
│   ├── .env.example       # Placeholder environment config only
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── api/           # client.ts (cookie auth, CSRF, single-flight refresh)
│   │   ├── components/    # AppShell layout & navigation
│   │   ├── contexts/      # AuthContext, ThemeContext
│   │   └── pages/         # auth, student, exams, opportunities, roles
│   ├── Dockerfile
│   ├── nginx.conf         # Reverse proxy + CSP & security headers
│   └── package.json
├── docs/                  # Architecture, Security, API, Setup, Testing, Overview & Roadmap
├── docker-compose.yml     # PostgreSQL 16 + Redis 7 (internal network) + Backend + Frontend
└── .gitignore
```

## 7. Quick Local Setup (Windows PowerShell)

See [docs/LOCAL_SETUP.md](docs/LOCAL_SETUP.md) for full instructions.

```powershell
# 1. Backend
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000

# 2. Frontend (separate terminal, from project root)
npm --prefix frontend run dev
```

Open `http://localhost:5173`. Copy `backend/.env.example` to `backend/.env` and configure `GEMINI_API_KEY` (or another AI provider) if you want live AI Mentor responses. Redis and SMTP are optional in local development.

## 8. Running Tests

```powershell
.\backend\.venv\Scripts\python.exe -m pytest backend\tests\ -v
.\frontend\node_modules\.bin\tsc.cmd -p frontend/tsconfig.json --noEmit
npm --prefix frontend run build
```

See [docs/TESTING.md](docs/TESTING.md) for exact verified results and tests not executable locally.

## 9. Documentation Index

- [docs/PROJECT_OVERVIEW.md](docs/PROJECT_OVERVIEW.md) — Problem statement, solution, vision & objectives
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — System, auth, Redis, AI & DB architecture with Mermaid diagrams
- [docs/SECURITY.md](docs/SECURITY.md) — Security model, threat mitigations & honest limitations
- [docs/API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md) — Implemented API routes & synthetic examples
- [docs/LOCAL_SETUP.md](docs/LOCAL_SETUP.md) — Windows PowerShell setup & troubleshooting
- [docs/TESTING.md](docs/TESTING.md) — Test suites, results & verification gaps
- [docs/ROADMAP.md](docs/ROADMAP.md) — Implemented vs. planned capabilities

### Hackathon Submission Package (`hackathon_submission/`)

- [PROJECT_SUMMARY.md](hackathon_submission/PROJECT_SUMMARY.md) · [PROBLEM_STATEMENT.md](hackathon_submission/PROBLEM_STATEMENT.md) · [SOLUTION.md](hackathon_submission/SOLUTION.md) · [INNOVATION.md](hackathon_submission/INNOVATION.md)
- [TECHNOLOGY_STACK.md](hackathon_submission/TECHNOLOGY_STACK.md) · [FEATURE_MATRIX.md](hackathon_submission/FEATURE_MATRIX.md) · [DEMONSTRATION_GUIDE.md](hackathon_submission/DEMONSTRATION_GUIDE.md) · [EVALUATOR_GUIDE.md](hackathon_submission/EVALUATOR_GUIDE.md)
- [KNOWN_LIMITATIONS.md](hackathon_submission/KNOWN_LIMITATIONS.md) · [FUTURE_SCOPE.md](hackathon_submission/FUTURE_SCOPE.md)

## 10. Contributors, Known Limitations & License

- **Founders & Core Contributors:** Omkar & Sonal *(add additional contributor names/links here as the team grows).*
- **External infra unverified locally:** Live Docker Compose (`redis:7-alpine`, `pgvector/pgvector:pg16`), real SMTP delivery, and HTTPS/TLS termination require a staging/production host.
- **Browser proctoring disclaimer:** Fullscreen/tab-switch telemetry cannot prevent external devices or OS-level tools.
- **Frontend dependency advisory:** `npm audit --omit=dev` flags `react-router` / `react-router-dom@6.30.6` (upgrade to `7.18.8` is a breaking major change — see [docs/SECURITY.md](docs/SECURITY.md)).
- **License:** No license has been selected yet. All rights are reserved by the project owners until a formal license is added.
