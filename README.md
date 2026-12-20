# Project ZENO

**Your Journey. Your Intelligence. Your Future.**
Founders: **Omkar & Sonal**

Project ZENO is a full-stack, AI-powered education, personal growth, career intelligence, and professional development ecosystem built as a modular monolith (**FastAPI + SQLAlchemy 2.0 + React + TypeScript + Tailwind CSS**).

## Quick Start (Local Development)

### 1. Backend API
```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```
API docs: `http://localhost:8000/docs` · Health: `http://localhost:8000/api/v1/health`

To enable live streaming responses in the **ZENO Personal AI Mentor**, copy `backend/.env.example` to `backend/.env` and set at least one real provider credential:
- `OPENAI_API_KEY`
- `GEMINI_API_KEY`
- `ANTHROPIC_API_KEY`
- or `ZENO_LOCAL_LLM_BASE_URL` (e.g. Ollama / vLLM)

*(ZENO intentionally returns HTTP `503` instead of generating fake or hardcoded AI responses when no provider is configured.)*

### 2. Frontend App
```powershell
cd frontend
npm run dev
```
Open `http://localhost:5173`.

### 3. Run Acceptance Test Suite
```powershell
.\backend\.venv\Scripts\python.exe -m pytest backend\tests\test_zeno_e2e.py -v
```

## Architecture & Engineering Documentation
All 10 required specification documents live in [`docs/`](./docs):
1. [PRODUCT_REQUIREMENTS.md](./docs/PRODUCT_REQUIREMENTS.md)
2. [SYSTEM_ARCHITECTURE.md](./docs/SYSTEM_ARCHITECTURE.md)
3. [DATABASE_SCHEMA.md](./docs/DATABASE_SCHEMA.md)
4. [AI_ARCHITECTURE.md](./docs/AI_ARCHITECTURE.md)
5. [SECURITY_MODEL.md](./docs/SECURITY_MODEL.md)
6. [DEVELOPMENT_ROADMAP.md](./docs/DEVELOPMENT_ROADMAP.md)
7. [TESTING_STRATEGY.md](./docs/TESTING_STRATEGY.md)
8. [DEPLOYMENT_GUIDE.md](./docs/DEPLOYMENT_GUIDE.md)
9. [API_DOCUMENTATION.md](./docs/API_DOCUMENTATION.md)
10. [KNOWN_LIMITATIONS.md](./docs/KNOWN_LIMITATIONS.md)

## Production Deployment
See [`docker-compose.yml`](./docker-compose.yml) for PostgreSQL + pgvector, Redis, FastAPI backend, and Nginx-served frontend build.
