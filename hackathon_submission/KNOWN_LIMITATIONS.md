# Known Limitations (Honest Assessment)

1. **Docker / Live Redis 7 Not Executed Locally:** `docker`, `redis-server`, and `podman` are not installed on the current Windows host. Redis wire protocol, `AUTH`, `SELECT`, `PING`, atomic sliding-window concurrency, disconnect `503`, fallback, and `SETEX`/`MGET` JTI revocation were tested against a real loopback TCP RESP2 server — **not** a live `redis:7-alpine` container.
2. **PostgreSQL 16 Not Live-Tested:** Production configuration is provided in `docker-compose.yml`, while local development and tests run on SQLite WAL.
3. **Live SMTP Delivery Untested:** Password recovery uses background `smtplib` dispatch with retry, verified via mocks; no live SMTP server credentials are configured.
4. **Browser E2E Automation Pending:** Backend APIs, TypeScript types, and Vite production builds are verified, but Playwright/Cypress interactive visual browser E2E tests have not yet been added.
5. **Frontend Dependency Advisory (`react-router-dom@6.30.6`):** `npm audit --omit=dev` flags 2 advisories (1 high, 1 moderate) in `react-router` `6.0.0 - 7.18.2`, fixed in breaking major `7.18.8`. Risk is reduced because ZENO is a client-side SPA without SSR `deserializeErrors` and uses internal navigation paths only.
6. **TOTP Secret Encryption at Rest:** `users.mfa_secret` is stored unencrypted in the DB column; envelope encryption via KMS/env key is planned before multi-tenant public launch.
7. **Browser-Level Exam Proctoring:** Fullscreen exit and tab-switch events are logged as telemetry only and cannot prevent secondary devices, printed notes, or OS-level tools.
8. **Python Vulnerability Scanner (`pip-audit`):** Not installed locally (`pip check` passed with zero dependency conflicts).
9. **Minor Dead Export:** `frontend/src/pages/student/StudentModules.tsx` still contains an unused legacy `OpportunitiesPage` export (`App.tsx` imports the upgraded `./pages/opportunities/OpportunitiesPage.tsx`).
10. **License Pending:** Owner must select a formal license before any public repository release.
