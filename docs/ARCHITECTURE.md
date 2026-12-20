# Project ZENO — System Architecture

## 1. High-Level Architecture

```mermaid
flowchart LR
    B["Browser SPA (React 18 + Vite)"] -->|"HTTPS / Proxy\nHttpOnly Cookies + X-CSRF-Token"| N["Nginx / Vite Dev Proxy"]
    N -->|"/api/v1/*"| API["FastAPI Backend"]
    API --> DB[("SQLite (local WAL)\nPostgreSQL 16 (Docker prod)")]
    API --> R[("Redis 7 (optional local,\nstrict required in prod)")]
    API --> LLM["AI Gateway\n(Gemini / OpenAI / Anthropic / Local)"]
    API --> SMTP["SMTP Server\n(BackgroundTasks)"]
    API --> RSS["Verified RSS News Feeds"]
```

## 2. Authentication, CSRF & Session Revocation Flow

```mermaid
sequenceDiagram
    participant UI as Browser SPA
    participant API as FastAPI (/api/v1)
    participant DB as SQLite / Postgres
    participant R as Redis / Local Fallback

    UI->>API: POST /auth/login (X-Zeno-Client: web)
    API->>R: Check sliding-window rate limit
    API->>DB: Verify scrypt hash (+ optional TOTP / recovery code)
    API->>DB: Store SHA-256 RefreshToken (family_id)
    API-->>UI: 200 OK + Set-Cookie (HttpOnly access, HttpOnly refresh, readable CSRF)

    UI->>API: POST /mentor/conversations (cookies + X-CSRF-Token)
    API->>API: Validate Origin & double-submit CSRF (hmac.compare_digest)
    API->>R: Check JTI & user-wide revocation cutoff
    API-->>UI: 201 Created + CSP & security headers

    UI->>API: POST /auth/logout (cookies + X-CSRF-Token)
    API->>R: SETEX zeno:rev:jti:<jti> (remaining TTL)
    API->>DB: Revoke RefreshToken family
    API-->>UI: 200 OK + Clear matching cookies
```

## 3. Refresh-Token Rotation & Single-Flight Concurrency

- **Frontend (`frontend/src/api/client.ts`):** `tryRefresh()` deduplicates concurrent `401` responses into one shared `inflightRefresh` promise across `apiRequest()`, `downloadWithAuth()`, and `streamMentorMessage()`.
- **Backend (`backend/app/api/v1/auth.py`):** Simultaneous overlapping `/auth/refresh` requests for the same token coalesce via `_RefreshFlight` (single leader performs atomic conditional `UPDATE ... WHERE id = :id AND revoked_at IS NULL`). Once the leader completes, there is **no grace window** — subsequent sequential replay immediately triggers `reuse_detected`, revoking the entire `family_id`.

## 4. Redis 7 Integration & Docker Topology

- `zeno_internal` (`internal: true`): isolates `backend`, `db` (`pgvector/pgvector:pg16`), and `redis` (`redis:7-alpine` with AOF persistence `zeno_redis_data:/data` and optional `REDIS_PASSWORD`). Neither `db` nor `redis` exposes host ports.
- `zeno_public`: connects `frontend` (port 80) and `backend` (port 8000).
- `GET /api/v1/health`: actively probes Redis with a 1-second freshness cache and reports `database_connected`, `redis` (`configured`, `connected`, `status`), and `rate_limiting` without leaking URLs or credentials.

## 5. Module Breakdown

- **Core (`backend/app/core/`):** `config.py`, `database.py`, `deps.py`, `security.py`, `rate_limiter.py` (RESP2 client + `DistributedRateLimiter` + `AccessTokenRevocationStore`), `totp.py` (RFC 6238), `audit.py`.
- **Models (`backend/app/models/`):** 66 relational tables covering identity/auth/MFA, education registry, roadmaps, adaptive plans, CBT exams, mentor memory, opportunities, news, ZENO Network, portfolios, notifications, and audit logs.
- **Services (`backend/app/services/`):** `llm_gateway.py`, `cbt_engine.py`, `domain_registry.py`, `career_engine.py`, `planner_engine.py`, `news_service.py`, `email_service.py`, `document_service.py`, `resume_service.py`.
- **Frontend (`frontend/src/`):** Single-page React app using cookie credentials (`credentials: "include"`), role-gated routes (`RequireAuth`), and distinct student/teacher/admin/parent portals.
