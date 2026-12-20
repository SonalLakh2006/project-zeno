# Project ZENO — Security & Privacy Model

## 1. Threat Model & Core Safeguards

Educational records—especially for minors in Class 11–12—are sensitive personal data. ZENO applies defense-in-depth aligned with **India's DPDP Act (2023)** principles (purpose limitation, consent, data minimization, access & erasure rights) and international standards (GDPR-equivalent controls).

## 2. Authentication & Session Management

- **Password hashing:** `hashlib.scrypt` (`n=2^14, r=8, p=1`, 16-byte random salt, constant-time `hmac.compare_digest` verification).
- **Access tokens:** Short-lived HS256 JWT (`ZENO_JWT_SECRET`, default 30 min expiry) carrying `sub`, `role`, `institution_id`, `iat`, `exp`, `jti`.
- **Refresh tokens:** Cryptographically random 256-bit opaque tokens stored as **SHA-256 hashes** in `refresh_tokens`, rotated on every refresh, revocable on logout/password change.
- **No secrets in frontend:** API keys and signing secrets live solely in backend environment variables.

## 3. Role-Based Access Control (RBAC) & Tenant Isolation

- Every private endpoint depends on `get_current_user` and explicit role checks (`require_role(...)`).
- **Student isolation:** Queries filter strictly by `student_id == current_user.id`. Requesting another student's records returns `403 Forbidden`.
- **Teacher isolation:** Teachers can access student records **only** for students enrolled in classrooms where `classroom.teacher_id == current_user.id` and matching `institution_id`.
- **Admin isolation:** Institution Admins are restricted to their `institution_id`.
- **Parent isolation:** Parents see read-only summaries **only** when an active, consented `parent_student_links` record exists.
- **Record provenance enforcement:** Students cannot mutate records with `provenance` in `("teacher_submitted", "institution_verified", "officially_verified")`.

## 4. Input Validation, Uploads & Rate Limiting

- Strict Pydantic v2 schemas reject invalid types, negative durations, oversized strings, and malformed UUIDs.
- File uploads: extension allowlist (`.pdf`, `.txt`, `.md`, `.csv`, `.json`, `.docx`, `.pptx`, `.png`, `.jpg`, `.jpeg`), 15 MB size limit, sanitized server-side UUID filename stored outside static web serving, SHA-256 hash recorded.
- In-memory sliding-window API rate limiting on auth and AI endpoints (configurable Redis backend in production).
- Security HTTP headers: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`.

## 5. Privacy, Consent & Minor Protections

- Explicit consent ledger (`consents`) covering terms, AI personalization, parent sharing, and public network profile.
- Minor accounts (`age < 18`): private messaging restricted to accepted classroom/connection contacts; public profile defaults to limited visibility; parental link option surfaced.
- **Data export (`GET /api/v1/privacy/export`):** Exports a complete JSON archive of the user's own data.
- **Account deletion (`DELETE /api/v1/privacy/account`):** Soft-deletes/anonymizes account, revokes all tokens, removes personal memories and active sessions (preserving institutional audit requirements as anonymized records).

## 6. Audit Logging

Immutable `audit_logs` records capture actor ID, role, action, target entity, outcome (`allowed`/`denied`), IP address, and timestamp for:
- Login / logout / failed logins / registration
- Cross-user access denials
- Record verifications & mark publications
- Career goal / roadmap switches
- Data exports & account deletion
- Moderation reports
