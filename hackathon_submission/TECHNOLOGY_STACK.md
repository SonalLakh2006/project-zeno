# Technology Stack

| Layer | Technology | Purpose |
| --- | --- | --- |
| **Backend API** | Python 3.15 (3.12+ compatible), FastAPI 0.168, Pydantic v2 | Async REST + SSE streaming API with 143+ OpenAPI paths |
| **ORM & Migrations** | SQLAlchemy 2, Alembic (installed), custom idempotent additive migrations | 66 relational tables; non-destructive SQLite/PostgreSQL schema upgrades |
| **Frontend** | React 18, TypeScript 5.7, Vite 6, Tailwind CSS 3, React Router 6.30.6, `lucide-react` | Responsive SPA with distinct Student, Teacher, Admin, and Parent portals |
| **Local Database** | SQLite (WAL mode, FK enforcement) | Zero-setup local development preserving existing records |
| **Production Database (Config)** | PostgreSQL 16 + `pgvector` (`docker-compose.yml`) | Scalable production relational & vector storage |
| **Caching / Rate Limit / Revocation** | Redis 7 (`redis:7-alpine`, stdlib RESP2 client) + thread-safe in-memory fallback | Atomic Lua sliding-window rate limiting & TTL-aligned JWT `jti` revocation |
| **AI Gateway** | Google Gemini (`x-goog-api-key`), OpenAI, Anthropic, OpenAI-compatible local endpoints | Streaming mentor chat, news explanations, AI draft question generation |
| **Auth & Security** | HttpOnly JWT cookies, `scrypt`, double-submit CSRF, RFC 6238 TOTP MFA (stdlib), CSP | Defense-in-depth auth without storing tokens in `localStorage` |
| **Email Service** | Python stdlib `smtplib` (TLS/STARTTLS, `BackgroundTasks`, 2-attempt retry) | Env-configured transactional password reset delivery |
| **Testing** | `pytest` (49 automated tests), `tsc --noEmit`, Vite build, `npm audit`, `pip check` | Isolated temp-DB regression, security, concurrency & RESP2 protocol tests |
