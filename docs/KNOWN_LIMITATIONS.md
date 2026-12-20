# Project ZENO — Known Limitations & External Dependencies

Honest documentation of current scope boundaries, unconfigured external dependencies, and engineering trade-offs.

## 1. External API Credentials Required for Multi-Provider AI Mentor
- ZENO ships **zero fake/mock LLM responses**.
- In this local environment, **`GEMINI_API_KEY`** is configured and verified live using **`gemini-3.5-flash-lite`** (with automatic fallback models `gemini-3.1-flash-lite,gemini-3.5-flash`). Legacy `gemini-2.5-flash` / `gemini-2.5-flash-lite` models return HTTP `404` for new Google AI keys.
- To add OpenAI, Anthropic, or local fallback providers in `backend/.env`, set:
  - `OPENAI_API_KEY` / `OPENAI_MODEL`
  - `ANTHROPIC_API_KEY` / `ANTHROPIC_MODEL`
  - `ZENO_LOCAL_LLM_BASE_URL` / `ZENO_LOCAL_LLM_MODEL` (e.g., Ollama / vLLM)
- When no provider is configured, `/api/v1/mentor/conversations/{id}/messages` intentionally returns HTTP `503`.

## 2. Live News Ingestion Depends on Outbound Network
- News articles are fetched from 6 real, public RSS feeds (BBC World, BBC Technology, BBC Science & Environment, BBC Business, MIT News AI, The Hindu National).
- In this environment, live refresh succeeded (`6/6` feeds, `57` articles cached in `backend/zeno.db`). In offline or firewalled deployments, the UI honestly shows `stale_cache` / `unavailable` status indicators without fabricating headlines.

## 3. Document Extraction Scope
- Plain text (`.txt`, `.md`, `.csv`, `.json`) and `.docx` (XML parsing via stdlib `zipfile`) extract text natively with zero extra C dependencies.
- Scanned image OCR and complex table parsing from scanned PDFs require external OCR libraries (`tesseract` / cloud OCR) not bundled by default. Text-based `.pdf` extraction uses `pypdf` when installed; otherwise uploaded PDFs are safely stored and marked `extraction_unavailable` for manual verification.

## 4. Resume PDF Export
- Server-side binary exports are provided natively in **DOCX** (OOXML via stdlib), **Markdown**, **JSON**, and **print-ready ATS HTML** (which users export directly to crisp vector PDF via browser Print → Save as PDF). Headless Chromium / WeasyPrint server-side PDF rendering is documented as a future production enhancement.

## 5. Examination Integrity Telemetry
- Browser fullscreen detection and tab-visibility change logging provide *basic integrity telemetry only*. They **cannot guarantee cheat prevention** and must not be represented as full proctored examination software. Webcam/identity verification is intentionally omitted until institutional consent workflows and encrypted media storage are provisioned.

## 6. Local Dev vs Production Infrastructure
- Local development uses SQLite (WAL mode), in-process rate limiting, and local disk storage outside web root.
- Production multi-node deployments should use PostgreSQL (+ pgvector), Redis (shared rate limit + ARQ/Celery background worker queue), and private S3-compatible object storage.

## 7. Snapdragon / On-Device NPU Acceleration
- Local inference via an OpenAI-compatible runtime (`ZENO_LOCAL_LLM_BASE_URL`) is supported architecturally.
- Native Qualcomm Snapdragon NPU / QNN SDK optimization is **not claimed** because target Snapdragon hardware and QNN toolchains are not present in this build environment.

## 8. Career & Opportunity Data Verification
- Seeded career pathways and opportunities reference official bodies (NTA, UPSC, NCTE, CBSE/CTET, UGC, AICTE, ICAI, NMC, PCI, INC, DAAD, UCAS, Common App, IEEE, etc.) with explicit `last_verified_date` and official URLs. Official eligibility rules, cutoffs, and recruitment deadlines change yearly; ZENO instructs learners to verify against the linked official notification before applying.
- **No fabricated college events or annual dates**: Official recurring entries intentionally leave `application_deadline` null (`is_recurring=true`) with a clear `deadline_note` directing learners to the official portal. Teachers and institution admins publish live, dated `college_event`, `workshop`, `conference`, `scholarship`, and `hackathon` entries directly through the Opportunities workspace.

## 9. Smart Opportunity Discovery & External Calendar Sync
- **Automated web scraping / live government portal polling is not built-in**: Many government exam portals use anti-bot gates, CAPTCHAs, or unstructured PDF circulars without public APIs. ZENO's `POST /api/v1/opportunities/discover/refresh` endpoint reports verified registry health rather than spoofing scraped results.
- **Calendar synchronization uses standard RFC 5545 `.ics` export** (`GET /api/v1/opportunities/calendar/export.ics`) compatible with Google Calendar, Microsoft Outlook, and Apple Calendar. Two-way OAuth calendar sync (Google Calendar API / Microsoft Graph) is an external integration requiring OAuth client credentials and user consent scopes not provisioned in this local environment.
- **Deadline reminders are in-app notifications**: Email/SMS/push delivery requires external SMTP, SMS gateway, or push provider credentials not configured locally.

## 10. Pathway Granularity Scope
- All 15 education domains are represented structurally in the registry (including Classes 1–12 & international equivalents, Arts, Commerce, Pure Science, Engineering branches, Medical & Allied Health, Teacher Education NTT/D.El.Ed/B.Ed/M.Ed/ITEP, Law, Management, Research, Vocational, Defence/Govt, and International Admissions).
- Detailed stage-by-stage competency graphs exist for 32 core pathways; highly niche sub-specialisations (e.g., individual country state nursing boards or niche surgical residencies) should continue expanding through teacher/domain-expert curation.

## 11. Deferred External Integrations (Documented Honestly)
- **Email / SMS / Browser Push Notifications**: In-app Notification Centre (`GET /api/v1/notifications`, unread badge, mark-all-read, delete) is implemented. Outbound SMTP email, SMS, and Web Push require external credentials not provisioned here.
- **Two-Way Google / Outlook Calendar OAuth**: Standard RFC 5545 `.ics` export is live (`GET /api/v1/opportunities/calendar/export.ics`). Direct OAuth calendar sync requires external client IDs/secrets.
- **Interactive Headless Browser E2E Suite**: Automated API integration tests (`20/20` passing), TypeScript checking, Vite production build, live Gemini API probe, and live RSS ingestion all passed. Playwright/Cypress UI automation and manual cross-browser walkthrough remain recommended prior to public production launch.
