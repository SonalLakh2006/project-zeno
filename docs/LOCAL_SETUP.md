# Project ZENO — Local Setup Guide (Windows PowerShell)

## Prerequisites
- **Python 3.12+** (tested on Python 3.15 in `backend\.venv`)
- **Node.js 20+** and `npm`
- *(Optional)* **Docker Desktop** for PostgreSQL 16 + Redis 7 production-like stack
- *(Optional)* **AI API key** (`GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, or Ollama URL)

## 1. Environment Configuration
Copy the placeholder file without committing secrets:

```powershell
Copy-Item backend\.env.example backend\.env
```

Edit `backend\.env` with your local values (leave Redis/SMTP blank for local dev fallback):
- `ZENO_ENV=development`
- `GEMINI_API_KEY=<your-key>` (optional; enables live AI Mentor)
- `GEMINI_MODEL=gemini-3.5-flash-lite`
- `ZENO_REDIS_URL=` (optional locally; e.g. `redis://127.0.0.1:6379/0`)
- `ZENO_SMTP_HOST=` / `ZENO_SMTP_FROM=` (optional locally; enables real reset emails)

## 2. Backend Setup & Startup
```powershell
cd backend
# First time only (if .venv does not exist):
# python -m venv .venv
# .\.venv\Scripts\pip.exe install -r requirements.txt

.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```
On startup, the backend automatically applies safe, idempotent additive migrations (`Base.metadata.create_all` + `ensure_schema_migrations`) without deleting existing records.

Verify health: `http://127.0.0.1:8000/api/v1/health`

## 3. Frontend Setup & Startup
Open a second PowerShell terminal at the repository root:

```powershell
# First time only (if node_modules does not exist):
# npm --prefix frontend install

npm --prefix frontend run dev
```
Open `http://localhost:5173`. Vite proxies `/api` requests automatically to `http://127.0.0.1:8000`.

## 4. Production Build & Docker Stack (Optional)
```powershell
npm --prefix frontend run build

# On a host with Docker Desktop / Docker Engine:
docker compose config
docker compose up --build -d
```

## 5. Demo Workflow Tips
1. Register a fresh **Student** account (or sign in to an existing local account) and pick any domain (e.g., Teacher Education `B.Ed`, Medical `MBBS`, or Engineering `CSE`).
2. Explore Dashboard → Career Roadmap → Today's Mission → CBT Self-Assessment Centre → Opportunities & `.ics` Calendar → AI Mentor → ZENO Network → Settings (optional TOTP MFA + DPDP export).
3. Register a **Teacher** account to create classrooms, manage question banks, schedule timed CBT exams, and publish opportunities.
4. For **Admin** testing in local dev only, temporarily set `ZENO_ALLOW_ADMIN_SELF_REGISTER=true` in `backend/.env` (keep `false` in production!).

## Troubleshooting
- **`503` from AI Mentor:** Verify `GEMINI_API_KEY` is configured in `backend/.env` and outbound internet is available.
- **`rate_limiting.backend: "in_memory_fallback"`:** Expected locally when `ZENO_REDIS_URL` is unset. Set `ZENO_REDIS_URL` to connect Redis 7.
- **`403 CSRF token missing or invalid`:** Ensure requests use `http://localhost:5173` (proxy) or include `X-CSRF-Token` matching the `zeno_csrf_token` cookie.
- **Database backup:** Always copy `backend\zeno.db` using SQLite's backup API before manual edits.
