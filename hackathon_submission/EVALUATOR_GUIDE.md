# Evaluator Guide

## System Requirements
- Windows 10/11 (PowerShell 5.1+)
- Python 3.12+ (existing virtualenv at `backend\.venv`)
- Node.js 20+ and `npm`
- Optional: Internet + `GEMINI_API_KEY` for live AI Mentor & live RSS news refresh

## Startup Commands
**Terminal 1 — Backend:**
```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

**Terminal 2 — Frontend:**
```powershell
npm --prefix frontend run dev
```

Visit **`http://localhost:5173`** (API health: `http://127.0.0.1:8000/api/v1/health` · OpenAPI docs: `http://127.0.0.1:8000/docs`).

## Demo Accounts Policy
- **No real user passwords or administrator credentials are published** in this repository.
- Evaluators should register fresh **Student**, **Teacher**, or **Parent** accounts directly on `/register` using synthetic emails (e.g., `eval.student@example.test`).
- For local **Admin** evaluation only, set `ZENO_ALLOW_ADMIN_SELF_REGISTER=true` temporarily in `backend/.env`, register a synthetic admin account, then set it back to `false`. (Never enable self-registration of admins in production.)

## Automated Verification Commands
```powershell
# All 49 backend, security, Redis protocol, MFA & concurrency tests (isolated temp DBs)
.\backend\.venv\Scripts\python.exe -m pytest backend\tests\ -v

# Frontend TypeScript check & production build
.\frontend\node_modules\.bin\tsc.cmd -p frontend/tsconfig.json --noEmit
npm --prefix frontend run build
```

## Known Evaluation Notes
- Local dev uses SQLite WAL and single-node in-memory fallback for rate limiting / JTI revocation (`GET /api/v1/health` reports this honestly).
- Redis 7, PostgreSQL 16, SMTP email delivery, and HTTPS/TLS are configured in `docker-compose.yml` / `.env.example` but not required to evaluate locally.
- AI Mentor requires a valid provider key (`GEMINI_API_KEY`, etc.) and internet access; without one it honestly returns HTTP `503`.
