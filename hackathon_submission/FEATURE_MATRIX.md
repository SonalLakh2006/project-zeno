# Feature Matrix

| Feature | Description | Implementation Status | Verification Status |
| --- | --- | --- | --- |
| Universal Education Coverage | 15 domains, 43 systems, 67 competencies, 50 prerequisites, 32 pathways (incl. B.Ed/D.El.Ed/NTT/M.Ed/ITEP, Medical, Engineering, Law, Commerce, Arts, Defence) | Implemented | Verified (`pytest`) |
| Adaptive Daily Learning Planner | Daily mission generation, smart rollover, task status updates, weakness remediation | Implemented | Verified (`pytest`) |
| Multi-Provider AI Mentor | Gemini (`x-goog-api-key`), OpenAI, Anthropic, local LLM, SSE streaming, persistent history & editable memory | Implemented | Verified (`pytest` honest `503` + live Gemini health probe) |
| CBT Examination System | Self-assessment modes (`10/20/50/75/100`), server-authoritative timer, recovery, palette, auto-submit, integrity logs, analytics | Implemented | Verified (`pytest` + `tsc` + build) |
| Teacher Portal & Question Bank | Classrooms, materials, grading, question bank, AI draft review, exam scheduling, descriptive evaluation, CSV formula-safe export | Implemented | Verified (`pytest` + RBAC tests) |
| Admin Portal & Session Revocation | Tenant-scoped overview, user directory, audit logs, immediate `revoke-sessions` | Implemented | Verified (`pytest` cross-tenant tests) |
| Smart Opportunity Intelligence | 31 verified official portal listings, teacher/admin publishing, tracker, ascending deadline calendar, `.ics` export | Implemented | Verified (`pytest`) |
| News & Current Affairs | Live RSS feeds, bookmarks, XML DTD/ENTITY hardening, domain-aware AI explanations | Implemented | Verified (`pytest` offline/XXE + build) |
| ZENO Network | Unique `ZENO IDs`, directory search, consent-gated connections, blocking, private DMs, communities, polls, comments | Implemented | Verified (`pytest` privacy/auth tests) |
| Portfolio & Resume Builder | Verified achievement sync, tailored resume export | Implemented | Verified (`pytest`) |
| Cookie Auth & CSRF Protection | HttpOnly access/refresh cookies, zero `localStorage` tokens, double-submit `X-CSRF-Token`, `Origin` check | Implemented | Verified (`pytest` + `tsc` + build) |
| Refresh Rotation & Single-Flight | `family_id` rotation, reuse detection, frontend & backend single-flight coalescing, cookie clearing on errors | Implemented | Verified (`pytest` 4-thread race test) |
| Immediate JWT `jti` Revocation | Redis-backed TTL revocation (+ local dev fallback) on logout, `logout-all`, password reset, admin revoke | Implemented | Verified (`pytest` + loopback RESP2) |
| Optional TOTP MFA | Stdlib RFC 6238 TOTP, replay guard, 8 SHA-256 hashed single-use recovery codes, password reauth | Implemented | Verified (`pytest` RFC 6238 vector + lifecycle) |
| Password Recovery | Enumeration-safe generic `200`, hashed CSPRNG expiring single-use token, background SMTP with retry | Implemented | Verified (`pytest` mocked SMTP) |
| Distributed Rate Limiting | Atomic Lua sliding window over RESP2 Redis 7, strict `503` mode, explicit local fallback | Implemented | Mocked RESP2 verified · Live Docker Redis NOT verified |
| Security Headers & CSP | Uniform CSP (`script-src 'self'`), `X-Frame-Options: DENY`, `nosniff`, `Cache-Control: no-store` on `/auth/*` | Implemented | Verified (`pytest` + live uvicorn probe) |
| DPDP / Privacy Controls | Consents, JSON data export, account anonymization/deletion, minor defaults | Implemented | Verified (`pytest`) |
| PostgreSQL 16 & Live Redis 7 Stack | Configured in `docker-compose.yml` with internal-only network & AOF persistence | Configured | Static check only (Docker unavailable locally) |
| Automated Browser E2E Tests | Playwright/Cypress visual click-through suite | Not implemented | Requires adding framework & live browser run |
