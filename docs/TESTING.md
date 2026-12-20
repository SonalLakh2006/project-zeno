# Project ZENO — Testing & Verification Guide

## Commands

```powershell
# Full backend, security, Redis protocol, and Phase 3.2 test suites
.\backend\.venv\Scripts\python.exe -m pytest backend\tests\ -v

# Frontend TypeScript check
.\frontend\node_modules\.bin\tsc.cmd -p frontend/tsconfig.json --noEmit

# Frontend production build
npm --prefix frontend run build

# Dependency checks
.\backend\.venv\Scripts\python.exe -m pip check
npm --prefix frontend audit --omit=dev
```

## Test Suites

| File | Tests | Coverage |
| --- | --- | --- |
| `backend/tests/test_zeno_e2e.py` | 22 | Health, multi-domain onboarding (Class 11 Doctor, B.Tech AI, B.Ed, D.El.Ed/NTT/M.Ed/ITEP), adaptive rollover, teacher classrooms/grading, marksheet upload, honest AI 503, cross-student isolation, portfolio/resume exports, news honesty, opportunities RBAC, legacy SQLite migration, ZENO IDs/messaging/communities, 50-question CBT exams, timer recovery, auto-submit, CSV reporting. |
| `backend/tests/test_security_audit.py` | 7 | Security headers, unauth & `alg=none` JWT rejection, admin self-reg block, RBAC & cross-user isolation, connection self-accept/block & private communities, SQLi/upload `.exe`/XML XXE/eval bounds/post-submit violation/CSV formula injection/secret redaction, rate-limit `429`. |
| `backend/tests/test_security_phase2.py` | 9 | HttpOnly cookie flags & web JSON token suppression, CSRF on cookie sessions (Bearer exempt), refresh rotation/reuse/expiry/`logout-all`, Redis fallback & strict `503`, password reset enumeration safety/hashing/expiry/single-use/session revoke, cookie cross-user isolation, concurrent single-flight refresh race + sequential reuse rejection, cookie deletion on logout & failed refresh/login, Compose Redis static check. |
| `backend/tests/test_redis_integration.py` | 5 | Loopback RESP2 TCP server: `AUTH`/`SELECT`/`PING`/shared 2-worker limit & secret-free `/health`, concurrent sliding-window (`12` threads, limit `5`), disconnect strict `503` + dev fallback, sensitive endpoint `429`, hardened Redis 7 Compose static check. |
| `backend/tests/test_security_phase32.py` | 6 | Immediate JTI revocation on logout, user-wide revocation on admin revoke (tenant-scoped), distributed RESP2 `SETEX`/`MGET` revocation, CSP & headers on `200`/`401`/`403` CSRF/`404`, strict `SameSite=None` & prod JWT secret validation, RFC 6238 TOTP vector + full MFA enroll/replay/recovery/disable lifecycle, background email dispatch. |

## Tests Not Executed in Local Sandbox
- **Live Redis 7 Docker container & `docker compose up`:** Docker, `redis-server`, and `podman` are not installed locally.
- **Live SMTP server delivery:** No SMTP credentials configured in sandbox (mocked via `unittest.mock.patch`).
- **Live PostgreSQL 16 integration:** Local dev uses SQLite WAL; PostgreSQL config exists in `docker-compose.yml` only.
- **Automated Playwright/Cypress browser E2E suite:** Not installed in `frontend/package.json`.
- **`pip-audit`:** Not installed in `backend/.venv` (only `pip check` ran cleanly).
