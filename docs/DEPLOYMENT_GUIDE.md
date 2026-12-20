# Project ZENO — Deployment Guide

## 1. Local Development (Zero-Config SQLite)

### Backend
```powershell
cd C:\Users\Ganesh\.gemini\antigravity\scratch\zeno\backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env   # Configure LLM keys if desired
uvicorn app.main:app --reload --port 8000
```

### Frontend
```powershell
cd C:\Users\Ganesh\.gemini\antigravity\scratch\zeno\frontend
npm install
npm run dev
```

Open `http://localhost:5173` (Vite proxies `/api` to `http://localhost:8000`).

## 2. Environment Variables (`backend/.env`)

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `ZENO_ENV` | No | `development` | `development` / `production` |
| `ZENO_DATABASE_URL` | No | `sqlite:///./zeno.db` | PostgreSQL DSN in prod (`postgresql+psycopg://...`) |
| `ZENO_JWT_SECRET` | **Prod** | Random dev warning | 32+ byte secret for HS256 JWT signing |
| `ZENO_STORAGE_DIR` | No | `./storage` | Upload directory outside public web root |
| `ZENO_CORS_ORIGINS` | No | `http://localhost:5173` | Comma-separated allowed origins |
| `ZENO_LLM_PRIMARY` | No | `auto` | `openai`, `gemini`, `anthropic`, `local`, or `auto` |
| `ZENO_LLM_FALLBACK` | No | `` | Optional fallback provider |
| `OPENAI_API_KEY` | For OpenAI | `` | OpenAI API key |
| `OPENAI_MODEL` | No | `gpt-4o-mini` | OpenAI model ID |
| `GEMINI_API_KEY` | For Gemini | `` | Google Gemini API key |
| `GEMINI_MODEL` | No | `gemini-2.5-flash` | Gemini model ID |
| `ANTHROPIC_API_KEY` | For Anthropic | `` | Anthropic API key |
| `ANTHROPIC_MODEL` | No | `claude-3-5-sonnet-latest` | Anthropic model ID |
| `ZENO_LOCAL_LLM_BASE_URL` | For Local AI | `` | OpenAI-compatible local server (e.g., Ollama / vLLM) |
| `ZENO_LOCAL_LLM_MODEL` | No | `` | Local model name |

## 3. Production Deployment (Docker Compose)

A `docker-compose.yml` is provided at the repo root orchestrating:
- `db`: PostgreSQL 16 + pgvector
- `redis`: Redis 7 (caching, rate-limiting, future background worker queue)
- `backend`: FastAPI + Gunicorn/Uvicorn workers (runs `alembic upgrade head` on boot)
- `frontend`: Static production Vite build served via Nginx with HTTPS reverse proxy recommended

## 4. Database Migrations

Never drop or overwrite user databases during upgrades:
```powershell
cd backend
alembic revision --autogenerate -m "describe_change"
alembic upgrade head
```

## 5. Security Checklist Before Production

- Set strong random `ZENO_JWT_SECRET`
- Restrict `ZENO_CORS_ORIGINS` to real HTTPS domains
- Use PostgreSQL with SSL and automated encrypted backups
- Move `ZENO_STORAGE_DIR` to S3-compatible private bucket with signed URLs
- Place behind TLS-terminating reverse proxy (Nginx/Caddy/Cloudflare)
