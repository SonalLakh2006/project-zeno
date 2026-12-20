# Project ZENO — Database Schema Design

All tables use string UUID primary keys (`id`), `created_at` / `updated_at` UTC timestamps, explicit foreign keys, tenant boundaries (`institution_id` where applicable), and indexes on hot lookup columns.

## 1. Identity, Tenant & Profile Entities

| Table | Purpose | Key Constraints / Indexes |
|---|---|---|
| `institutions` | Schools, colleges, universities, coaching institutes | Unique `slug`, `country`, `tenant_status` |
| `users` | Auth accounts (`student`, `teacher`, `admin`, `parent`) | Unique lowercase `email`, `scrypt` password hash, `is_active`, `deleted_at` |
| `refresh_tokens` | Rotatable, revocable session tokens | Hashed token (`sha256`), `expires_at`, `revoked_at` |
| `consents` | DPDP/GDPR consent records (AI context, parent link, data processing) | Indexed `(user_id, consent_type)` |
| `parent_student_links` | Consent-gated guardian view links | Unique `(parent_id, student_id)`, `status` |
| `student_profiles` | Evolving learner profile (background, goals, learning speed, consistency, preferences, study time) | Unique `user_id`, JSON `accessibility_prefs`, `learning_style` |
| `teacher_profiles` | Department, qualifications, specialization | Unique `user_id` |
| `education_histories` | School/college history, board, stream, marks | Indexed `user_id`, `provenance` |

## 2. Education Domain Registry & Career Knowledge Graph

| Table | Purpose | Key Constraints / Indexes |
|---|---|---|
| `education_domains` | Modular registry (`school`, `engineering`, `medical`, `professional`, `defence_govt`, `higher_ed`, `working_prof`) | Unique `code` |
| `education_systems` | Boards/curricula (CBSE, ICSE, IB, Cambridge, B.Tech, MBBS, etc.) | FK `domain_id`, `country` |
| `competencies` | Skills, subjects, and conceptual units | Unique `code`, `domain_id`, `category` |
| `competency_prerequisites` | Directed acyclic prerequisite graph edges (`prerequisite_id` → `competency_id`) | Unique edge pair, `strength` |
| `career_pathways` | Structured careers (IAS Officer, AI Engineer, Doctor, CA, Defence Officer, etc.) | Unique `code`, `domain_id`, `country`, `eligibility_summary`, `official_sources` |
| `pathway_stages` | Ordered learning stages, exams, qualifications for a pathway | FK `pathway_id`, `stage_order`, `required_competency_ids` |
| `student_goals` | Active/draft/archived career ambitions | Indexed `(student_id, status)` |
| `roadmaps` | Draft/active/superseded roadmaps with diff preview support | FK `student_id`, `pathway_id`, `status` (`draft`/`active`/`archived`) |
| `roadmap_milestones` | Concrete milestones linked to competencies & stages | FK `roadmap_id`, `status`, `due_date` |

## 3. Adaptive Daily Learning Engine

| Table | Purpose | Key Constraints / Indexes |
|---|---|---|
| `daily_plans` | One adaptive plan per student per date | Unique `(student_id, plan_date)` |
| `daily_tasks` | Actionable tasks with objective, rationale, duration, difficulty, resources, checklist | FK `plan_id`, `competency_id`, `status`, `source_type` (`career`/`academic`/`revision`) |
| `task_sessions` | Actual logged focus sessions | FK `task_id`, `duration_minutes`, `notes` |
| `spaced_repetition_items` | Retrieval practice schedule per competency | Unique `(student_id, competency_id)`, `next_review_at`, `interval_days`, `ease_factor` |
| `recommendations` | Explainable recommendations (observation, why, action, status) | Indexed `(student_id, status)` |

## 4. AI Mentor & Persistent Memory

| Table | Purpose | Key Constraints / Indexes |
|---|---|---|
| `conversations` | Chat threads per user | Indexed `(user_id, updated_at)` |
| `conversation_messages` | Messages with role, content, model/provider metadata, sources, feedback | FK `conversation_id` |
| `user_memories` | User-reviewable persistent memories (struggles, preferences, goals) | Indexed `(user_id, is_active)`, `source`, `approved_by_user` |

## 5. Academic Management & Teacher Portal

| Table | Purpose | Key Constraints / Indexes |
|---|---|---|
| `classrooms` | Teacher-managed classes within an institution | FK `institution_id`, `teacher_id`, unique `invite_code` |
| `classroom_enrollments` | Student enrollment in classrooms | Unique `(classroom_id, student_id)` |
| `academic_subjects` | Student or classroom subjects, credits, syllabus | Indexed `(student_id)` / `(classroom_id)` |
| `academic_records` | Internal/exam marks, attendance, with provenance & verification | Indexed `(student_id, subject_id)`, `provenance`, `verification_status` |
| `uploaded_documents` | Stored files (marksheets, syllabi, certs, materials) | `storage_key`, `extracted_json`, `verification_status`, `sha256` |
| `learning_materials` | Organized `Institution -> Class -> Subject -> Unit -> Topic` | FK `classroom_id`, `uploaded_by` |
| `assignments` | Written, coding, project, research, quiz assignments | FK `classroom_id`, `due_date`, `max_marks` |
| `assignment_submissions` | Student submissions, teacher marks & feedback | Unique `(assignment_id, student_id)` |
| `examinations` | Timed exams with integrity settings & date | FK `classroom_id`, `scheduled_at`, `duration_minutes` |
| `exam_integrity_events` | Transparent browser telemetry logs (tab hidden, fullscreen exit) | FK `attempt_id`, `event_type` |

## 6. Assessments & Skill Intelligence

| Table | Purpose | Key Constraints / Indexes |
|---|---|---|
| `assessments` | Diagnostic, subject, skill, coding, competitive tests | `competency_id`, `difficulty`, `question_bank_json` |
| `assessment_attempts` | Student answers, auto/manual score, weak topics | FK `assessment_id`, `student_id` |
| `skill_proficiencies` | Evidence-backed competency mastery (`0..100`, level, evidence count) | Unique `(student_id, competency_id)` |

## 7. Portfolio & Resume Generation

| Table | Purpose | Key Constraints / Indexes |
|---|---|---|
| `portfolio_items` | Projects, achievements, certifications, internships, publications, volunteering, leadership | Indexed `(student_id, item_type)`, `provenance`, `verification_status` |
| `resumes` | Versioned resumes generated from DB records | FK `student_id`, `template`, `included_item_ids`, `approved_at` |

## 8. News & Opportunity Intelligence

| Table | Purpose | Key Constraints / Indexes |
|---|---|---|
| `news_sources` | Verified RSS/Atom feeds with category & domain tags | Unique `feed_url`, `is_active` |
| `news_articles` | Cached articles with original publisher, link, timestamp, summary, why-it-matters | Unique `source_url`, indexed `published_at` |
| `opportunities` | Scholarships, internships, exams, fellowships, hackathons | `country`, `deadline`, `official_url`, `last_verified_at` |

## 9. ZENO Network, Notifications & Audit

| Table | Purpose | Key Constraints / Indexes |
|---|---|---|
| `connections` | Connection requests (`pending`/`accepted`/`rejected`/`blocked`) | Unique `(requester_id, addressee_id)` |
| `direct_messages` | Private messages between connected users | Indexed `(sender_id, recipient_id, created_at)` |
| `communities` | Study/interest/project communities | Unique `slug`, `category` |
| `community_members` | Membership | Unique `(community_id, user_id)` |
| `community_posts` | Discussions, project ideas, achievement posts | FK `community_id`, `author_id` |
| `moderation_reports` | User/content reports for safety & minor protection | Indexed `status` |
| `notifications` | Actionable, non-spammy notifications | Indexed `(user_id, is_read, created_at)` |
| `audit_logs` | Immutable security & access event log | Indexed `(actor_id, action, created_at)` |
