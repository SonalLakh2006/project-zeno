# Project ZENO — API Documentation

Base URL: `/api/v1` · Interactive OpenAPI docs available at `/docs` when backend is running.

All authenticated endpoints accept **either** HttpOnly `zeno_access_token` cookies (with `X-CSRF-Token` double-submit header on unsafe methods) **or** `Authorization: Bearer <access_token>`.

## Health & System
- `GET /health` — Service health, `backend_available`, `database_connected`, `redis` (`configured`, `connected`, `status`), LLM provider status, and `rate_limiting` metadata (never leaks URLs, passwords, or API keys)

## Authentication, Recovery & Optional MFA (`/auth`)
- `GET /auth/csrf` — Bootstrap/refresh double-submit `zeno_csrf_token` cookie
- `POST /auth/register` — Register `student`, `teacher`, or `parent` (`admin` blocked unless `ZENO_ALLOW_ADMIN_SELF_REGISTER=true`) · Rate-limited
- `POST /auth/login` — Authenticate (`scrypt` + optional `mfa_code` / recovery code). Sets HttpOnly cookies; `X-Zeno-Client: web` omits raw JWTs from body · Rate-limited
- `POST /auth/refresh` — Rotate refresh token (single-flight coalescing + atomic DB update + family reuse detection) · Rate-limited
- `POST /auth/logout` — Revoke current access JWT `jti` immediately + revoke refresh family + clear matching cookies
- `POST /auth/logout-all` — Revoke all refresh tokens + immediate user-wide access JWT revocation
- `POST /auth/forgot-password` — Enumeration-safe generic `200`, hashed CSPRNG expiring token, background SMTP dispatch · Rate-limited
- `POST /auth/reset-password` — Single-use reset token verification, password update, full session revocation · Rate-limited
- `GET /auth/mfa/status` — Optional TOTP MFA status & remaining recovery code count
- `POST /auth/mfa/setup` — Password-reauth required; returns Base32 secret & `otpauth://` URI
- `POST /auth/mfa/enable` — Verifies live 6-digit TOTP; activates MFA & returns 8 single-use recovery codes once
- `POST /auth/mfa/disable` — Password + TOTP/recovery code required to disable
- `POST /auth/mfa/recovery-codes/regenerate` — Password + TOTP required to rotate recovery codes
- `GET /auth/me` — Current user summary + `mfa_enabled` + profile completion status
- `PUT /auth/onboarding/student` / `PUT /auth/onboarding/teacher` — Progressive role-specific onboarding

## Admin Controls (`/admin`)
- `GET /admin/overview` — Tenant-scoped institution user counts & audit logs (`admin` only)
- `GET /admin/users` — Tenant-scoped user directory including `mfa_enabled` (`admin` only)
- `POST /admin/users/{target_user_id}/revoke-sessions` — Tenant-scoped immediate revocation of all refresh tokens & active access JWTs (`admin` only)

## Education Domains & Career Intelligence (`/careers`)
- `GET /careers/domains` — Modular education domains and systems
- `GET /careers/pathways` — Filterable career pathways across Science, Commerce, Arts, Engineering, Medical, Defence/Govt, Professional, Higher Ed, Working Prof
- `GET /careers/pathways/{code}` — Detailed pathway with eligibility, prerequisites graph, stages, official sources
- `GET /careers/competencies/{code}/graph` — Prerequisite DAG nodes & edges
- `POST /careers/roadmaps/draft` — Generate a draft roadmap (and impact diff if switching goals)
- `POST /careers/roadmaps/{roadmap_id}/activate` — Commit draft roadmap as active (archives prior)
- `GET /careers/roadmaps/active` — Active roadmap + milestones
- `PATCH /careers/milestones/{milestone_id}` — Update milestone status

## Adaptive Daily Learning Engine (`/planner`)
- `GET /planner/today` — Retrieve (or adaptively generate) today's plan
- `POST /planner/generate` — Force adaptive plan regeneration for a given date (e.g., tomorrow preview)
- `PATCH /planner/tasks/{task_id}` — Update task status (`not_started`, `in_progress`, `completed`, `partially_completed`, `difficult`, `rescheduled`), reason, and logged minutes
- `POST /planner/tasks` — Add custom learning task
- `GET /planner/recommendations` — Explainable recommendations (observation, why, action)
- `POST /planner/recommendations/{rec_id}/respond` — Accept or reject recommendation
- `GET /planner/dashboard` — Compact student dashboard aggregate

## AI Mentor & Persistent Memory (`/mentor`)
- `GET /mentor/status` — Configured providers and availability (no secrets)
- `GET /mentor/conversations` — List user conversations (supports search `q`)
- `POST /mentor/conversations` — Create new conversation
- `GET /mentor/conversations/{id}` — Load conversation messages
- `DELETE /mentor/conversations/{id}` — Delete conversation
- `POST /mentor/conversations/{id}/messages` — Send message & stream SSE response from live LLM (returns `503` if unconfigured/unavailable)
- `POST /mentor/messages/{msg_id}/feedback` — Upvote/downvote response
- `GET /mentor/memories` / `POST /mentor/memories` / `PATCH /mentor/memories/{id}` / `DELETE /mentor/memories/{id}` — Full memory review & privacy controls

## Academics & Documents (`/academics`)
- `GET /academics/subjects` / `POST /academics/subjects` / `DELETE /academics/subjects/{id}`
- `GET /academics/records` / `POST /academics/records` (students read own; `403` for other students)
- `GET /academics/students/{student_id}/records` — Strictly RBAC-checked (self, enrolled teacher, consented parent, same-institution admin; else `403`)
- `POST /academics/documents/upload` — Multipart upload, SHA-256 hash, extraction, `pending_verification`
- `POST /academics/documents/{id}/verify` — Confirm extracted info before creating official record
- `GET /academics/documents` — List user documents

## Teacher Portal (`/teacher`)
- `GET /teacher/dashboard` — Teacher summary (classes, pending evaluations, upcoming exams)
- `GET /teacher/classrooms` / `POST /teacher/classrooms`
- `POST /teacher/classrooms/join` — Student joins classroom by invite code
- `GET /teacher/classrooms/{id}` — Enrolled students & analytics
- `POST /teacher/classrooms/{id}/materials` — Upload learning material (Institution → Class → Subject → Unit → Topic)
- `GET /teacher/classrooms/{id}/materials`
- `POST /teacher/classrooms/{id}/assignments` / `GET /teacher/assignments/{id}/submissions`
- `POST /teacher/assignments/{id}/submit` — Student submits assignment
- `POST /teacher/submissions/{id}/grade` — Teacher grades & sets `teacher_submitted` provenance
- `POST /teacher/classrooms/{id}/exams` / `POST /teacher/exams/{id}/integrity-event`
- `GET /teacher/classrooms/{id}/analytics`

## Assessments & Skill Intelligence (`/assessments`)
- `GET /assessments` — Available diagnostic/subject/skill tests
- `POST /assessments/{id}/attempt` — Submit answers, auto-grade, update `skill_proficiencies`, flag weaknesses & enqueue revision
- `GET /assessments/skills` — Evidence-backed proficiency ledger & weak areas

## Portfolio & Resumes (`/portfolio`)
- `GET /portfolio/items` / `POST /portfolio/items` / `PATCH /portfolio/items/{id}` / `DELETE /portfolio/items/{id}`
- `GET /portfolio/resumes` / `POST /portfolio/resumes/generate` / `GET /portfolio/resumes/{id}/export?format=html|md|docx|json`

## News & Opportunities (`/intel`)
- `GET /intel/news` — Personalized cached news with honest `source_status` (`live`, `stale_cache`, `unavailable`)
- `POST /intel/news/refresh` — Fetch live RSS/Atom feeds
- `GET /intel/opportunities` — Filterable verified opportunities

## ZENO Network & Notifications (`/network`, `/notifications`)
- `GET /network/directory` — Searchable profiles (respects minor/privacy settings)
- `GET /network/connections` / `POST /network/connections/request` / `PATCH /network/connections/{id}`
- `GET /network/messages/{user_id}` / `POST /network/messages`
- `GET /network/communities` / `POST /network/communities/{id}/join` / `GET /network/communities/{id}/posts` / `POST /network/communities/{id}/posts`
- `POST /network/reports` — Safety & moderation report
- `GET /notifications` / `PATCH /notifications/{id}/read`

## Admin, Parent & Privacy (`/admin`, `/parent`, `/privacy`)
- `GET /admin/overview`, `GET /admin/users`, `GET /admin/audit-logs`
- `GET /parent/students`, `POST /parent/link`
- `GET /privacy/consents`, `POST /privacy/consents`, `GET /privacy/export`, `DELETE /privacy/account`
