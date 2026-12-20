# Project ZENO — Development Roadmap

## Completed (Implemented & Locally Verified)
- Universal Education Coverage (15 domains, 43 systems, 67 competencies, 50 prerequisites, 32 pathways including Teacher Education NTT/D.El.Ed/B.Ed/M.Ed/ITEP).
- Adaptive Daily Learning Planner with rollover and assessment-driven remediation.
- Multi-provider AI Mentor Gateway (Gemini `x-goog-api-key`, OpenAI, Anthropic, local OpenAI-compatible) with streaming, memory, and secret redaction.
- Professional CBT Examination System (Student Self-Assessment modes 10–100, teacher question bank, AI drafts, server-authoritative timer, integrity event logging, descriptive evaluation, CSV export).
- Smart Opportunity Intelligence (31 official portal listings, teacher/admin publishing, tracker, calendar, `.ics` export).
- Live RSS News & Current Affairs with DTD/ENTITY protection and domain-aware AI explanations.
- ZENO Network (`ZENO IDs`, global search, consent-gated connections, blocking, private DMs, communities, polls, comments).
- Portfolio verified sync & tailored resume generation.
- HttpOnly Cookie Auth, Double-Submit CSRF, Refresh-Token Rotation & Reuse Detection, Single-Flight Concurrency Protection.
- Immediate JWT `jti` & User-Wide Revocation (Redis + in-memory fallback), Admin Session Revocation.
- Optional RFC 6238 TOTP MFA + Single-Use SHA-256 Recovery Codes.
- Password Recovery with Hashed Single-Use Expiring Tokens & Background SMTP Dispatch.
- CSP & Consistent Security Headers across Backend and Nginx.

## Pending Infrastructure Verification (Staging / Pre-Production)
- Deploy & test `docker-compose.yml` against real `redis:7-alpine` and `pgvector/pgvector:pg16` containers.
- Configure real transactional SMTP provider (SPF/DKIM/DMARC).
- HTTPS/TLS reverse proxy termination with `ZENO_ENV=production` and `ZENO_COOKIE_SECURE=true`.
- Automated Playwright/Cypress browser E2E test suite & CI pipeline.

## Planned Future Enhancements
- Envelope encryption of `users.mfa_secret` at rest via KMS / key-rotation secret.
- Migrate `react-router-dom` from `v6.28` to `v7.x` (clears current `npm audit` advisories).
- Connection pooling (`redis.asyncio`) for high-throughput Redis workloads.
- External calendar sync (Google Calendar / Outlook OAuth) and push/email deadline reminders.
- Institutional SSO (SAML / OIDC) and multi-campus analytics dashboards.
- Optional malware scanning (e.g., ClamAV) for uploaded student/teacher documents.
