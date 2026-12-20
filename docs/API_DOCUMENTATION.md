# Project ZENO — API Documentation

Base URL: `/api/v1` · Interactive OpenAPI docs available at `/docs` when backend is running.

All authenticated endpoints require `Authorization: Bearer <access_token>`.

## Health & System
- `GET /health` — Service health, database connectivity, LLM provider configuration status (never leaks keys)

## Authentication & Onboarding (`/auth`)
- `POST /auth/register` — Register `student`, `teacher`, `admin`, or `parent` account
- `POST /auth/login` — Authenticate and receive access + rotating refresh tokens
- `POST /auth/refresh` — Rotate refresh token for fresh access token
- `POST /auth/logout` — Revoke refresh token
- `GET /auth/me` — Current user summary + profile completion status
- `PUT /auth/onboarding/student` — Progressive student onboarding profile update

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
