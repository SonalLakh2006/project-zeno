# Project ZENO — Testing Strategy

## 1. Testing Layers

1. **API & Domain Acceptance Tests (`backend/tests/test_zeno_e2e.py`)**: Uses FastAPI `TestClient` against an isolated temporary SQLite database verifying full request → service → DB persistence → response cycles.
2. **RBAC & Security Tests**: Ensures cross-student reads are denied (`403`), teachers cannot touch unrelated classes, students cannot overwrite teacher-verified records, and revoked tokens are rejected (`401`).
3. **Frontend Type Check & Production Build**: `npx tsc --noEmit` and `npm run build` ensure zero TypeScript errors and clean Vite bundling.
4. **Honest External Failure Tests**: Verifies AI Mentor returns `503` (never fake answers) when no API key is set, and News gracefully surfaces stale cache or honest fetch errors when RSS feeds are unreachable.

## 2. Critical Acceptance Scenarios Covered

| # | Scenario | Expected Verification |
|---|---|---|
| 1 | Class 11 student wants to become a doctor | India/NEET/MBBS pathway constructed, prerequisites & exams listed, first-day adaptive plan generated |
| 2 | B.Tech student wants to become an AI engineer | Prerequisite-ordered technical roadmap stages generated (Python → Fundamentals → DSA → Math → ML → DL) |
| 3 | Student does not complete today's tasks | Next day's plan adapts (breaks down / reschedules / carries critical items) instead of blindly duplicating |
| 4 | Student completes skill assessment poorly | Proficiency recorded as low/evidence-backed; weakness flagged; targeted revision task injected into daily plan |
| 5 | Teacher uploads PDF/material | File stored safely outside web root, SHA-256 recorded, assigned to classroom/subject/topic |
| 6 | Student uploads marksheet/document | Text extracted where supported, status set to `pending_verification`, student verifies before committing to academic record |
| 7 | AI mentor asked unfamiliar question | Routes directly through configured LLM provider with dynamic context (no hardcoded response branches) |
| 8 | AI mentor unavailable / no API key | Returns HTTP `503 Service Unavailable` with explicit configuration guidance; UI shows honest error state |
| 9 | Student requests another student's private records | Rejected with `403 Forbidden` and logged in `audit_logs` |
| 10 | Student adds completed project | Saved to `portfolio_items`, immediately selectable in resume builder with provenance badge and DOCX/Markdown export |
| 11 | News API / RSS feed unavailable | Returns honest status (`stale_cache` or `unavailable`) with original publication timestamps; never fabricates headlines |
| 12 | Student changes career goal | Draft roadmap preview & diff generated first; existing active roadmap preserved until user explicitly approves switch |
