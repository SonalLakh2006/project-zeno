# Project ZENO — Security Architecture & Known Limitations

> ZENO implements defense-in-depth controls appropriate for a security-conscious hackathon and staging baseline. It does **not** claim formal security certification (e.g., SOC 2, ISO 27001) or completed external penetration testing.

## Implemented Controls

1. **Password Security:** Python stdlib `scrypt` (`N=16384, r=8, p=1`, 16-byte salt) with constant-time comparison and dummy-hash verification on unknown emails (prevents timing user enumeration).
2. **Cookie & Token Architecture:**
   - `zeno_access_token`: `HttpOnly`, `SameSite=Lax`, `Path=/api`, `Secure` automatically enabled when `ZENO_ENV=production`.
   - `zeno_refresh_token`: `HttpOnly`, `SameSite=Lax`, `Path=/api/v1/auth`.
   - `zeno_csrf_token`: Readable by JS for double-submit `X-CSRF-Token` header.
   - `ZENO_COOKIE_SAMESITE=none` without `ZENO_COOKIE_SECURE=true` is rejected at startup.
   - Production `ZENO_JWT_SECRET` shorter than 32 characters is rejected at startup.
   - Zero JWTs stored in browser `localStorage` or `sessionStorage`.
3. **CSRF Protection:** Double-submit cookie + `X-CSRF-Token` header (`hmac.compare_digest`) + `Origin` validation enforced on `POST`/`PUT`/`PATCH`/`DELETE` for cookie-authenticated sessions (Bearer API clients exempt).
4. **Immediate Session Revocation & Refresh Rotation:**
   - Refresh tokens are CSPRNG, SHA-256 hashed at rest, grouped by `family_id`, rotated atomically, and protected against replay via reuse detection.
   - Single-flight coalescing prevents parallel browser refreshes from causing false reuse alarms.
   - Single-session `/logout` revokes the access JWT's `jti` immediately; `/logout-all`, `/reset-password`, and admin `POST /api/v1/admin/users/{id}/revoke-sessions` revoke all active access JWTs via Redis/store user cutoff keys (`zeno:rev:user:{id}`).
5. **Optional TOTP MFA:** Pure-stdlib RFC 6238 TOTP (`±1` step tolerance, `mfa_last_step` replay guard) + 8 SHA-256 hashed single-use recovery codes. Password re-authentication required for setup, disable, and regeneration.
6. **Distributed Rate Limiting:** Atomic Lua sliding-window script over RESP2 (`redis://` / `rediss://`). Strict mode fails closed (`503`) on outage; dev fallback explicitly warns and reports `distributed: false`.
7. **Password Recovery:** Enumeration-safe generic `200`, SHA-256 hashed single-use expiring tokens, background SMTP dispatch (`BackgroundTasks`) with retry to mitigate synchronous latency leaks.
8. **HTTP Security Headers & CSP:** Applied uniformly to `200`, `400`, `401`, early `403` CSRF rejections, `404`, `422`, `429`, and `500` responses:
   - `Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com data:; img-src 'self' data: blob: https:; connect-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'self'; form-action 'self'`
   - `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `X-XSS-Protection: 0`, `Cache-Control: no-store` on `/api/v1/auth/*`, and production `Strict-Transport-Security`.
9. **Input, Parser & API Hardening:** Admin self-registration blocked by default, SQLAlchemy parameterised queries, upload extension checks, RSS XML DTD/ENTITY rejection + 5 MB cap, CSV formula injection neutralization, Gemini key sent via `x-goog-api-key` header (not URL query string), and secret redaction across AI error paths.

## Known Limitations & Unresolved Items

- **Frontend dependency advisory (`npm audit --omit=dev`):** `react-router` / `react-router-dom@6.28.0` has 2 advisories (1 high, 1 moderate) fixed in breaking major upgrade `react-router-dom@7.18.8`. ZENO uses client-side SPA routing (no SSR hydration `deserializeErrors` and internal routes only). Plan controlled migration to React Router v7 post-hackathon.
- **External infra unverified locally:** Real Redis 7 container, real SMTP server, PostgreSQL 16, and HTTPS/TLS reverse proxy termination have not been tested in a deployed host environment.
- **In-process single-flight refresh & fallback store:** Single-node memory is used only when Redis is unconfigured locally; production requires Redis for distributed rate limiting, JTI revocation, and multi-worker consistency.
- **Browser CBT monitoring:** Fullscreen/tab-switch logging records telemetry only and cannot prevent external devices or OS-level tools.
- **Style CSP:** `'unsafe-inline'` is scoped strictly to `style-src` for Tailwind/React inline styles (`script-src` has **no** `'unsafe-inline'` or `'unsafe-eval'`).
- **TOTP secret encryption at rest:** `users.mfa_secret` is currently stored directly in the DB column (recommended enhancement: envelope-encrypt with a KMS/env key before public multi-tenant launch).
- **React Router advisory:** Exact installed version is `react-router-dom@6.30.6` (`react-router@6.30.6`). Fixed in breaking major `7.18.8`.

## Responsible Disclosure
If you discover a security vulnerability in Project ZENO, please do **not** open a public issue or disclose exploit details publicly. Report the issue privately to the project maintainers (Founders: Omkar & Sonal) with:
- Affected endpoint, page, or component.
- Minimal steps to reproduce (using synthetic accounts only — never real user data).
- Potential impact assessment.

Maintainers will acknowledge the report, verify the issue in an isolated environment, prepare a fix, and disclose remediation details once resolved.

