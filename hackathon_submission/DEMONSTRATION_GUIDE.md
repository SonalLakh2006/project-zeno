# Live Demonstration Guide (10–12 Minutes)

> **Preparation:** Start backend (`uvicorn app.main:app --reload --port 8000` inside `backend/`) and frontend (`npm --prefix frontend run dev` at root), then open `http://localhost:5173`. Ensure `GEMINI_API_KEY` is configured in `backend/.env` if demonstrating live AI responses.

1. **Landing / Sign-In (`1 min`):** Highlight role-separated brand panel, clean typography, dark/light theme toggle, and "Forgot password?" link.
2. **Student Registration & Domain-Specific Onboarding (`1.5 min`):** Register a fresh student account. Select **Teacher Education (`B.Ed`)** (or **Engineering / Medical**) and point out how subjects, boards (NCTE/SCERT/NMC/CBSE), and placeholders adapt immediately.
3. **Career Roadmap & Prerequisite Graph (`1 min`):** Show domain-authentic milestones with zero engineering leakage into non-engineering tracks.
4. **Student Dashboard & Today's Mission (`1 min`):** Demonstrate daily learning tasks, status updates, and adaptive progress tracking.
5. **AI Mentor (`1.5 min`):** Start a conversation, ask a domain-specific question (e.g., lesson planning for B.Ed or binary search trees for CSE), show SSE streaming, persistent history, and memory controls.
6. **CBT Examination Centre (`1.5 min`):** Launch a Quick 10-question (or Standard 50-question) timed self-assessment. Refresh the browser mid-exam to show the **server-authoritative countdown timer does not reset** and answers remain saved. Submit and inspect topic-wise analytics.
7. **Opportunities & Deadline Calendar (`1 min`):** Browse verified official portals, track an opportunity, view chronological deadlines, and trigger `.ics` calendar export.
8. **News & Current Affairs (`0.5 min`):** Show publisher attribution, category filter, bookmarks, and honest status banner when offline/online.
9. **ZENO Network (`0.5 min`):** Show unique `ZENO ID`, global directory search, and communities/polls.
10. **Teacher Portal (`1 min`):** Sign in as a teacher to show classrooms, question bank, AI draft review (never auto-published), scheduled CBT exams, and opportunity publishing.
11. **Admin Portal & Security (`1 min`):** Open DevTools → Application → Local Storage to prove **zero JWT tokens** are stored there (HttpOnly cookies + double-submit CSRF only). Mention optional TOTP MFA in **Settings & Privacy**, and show `/api/v1/health` reporting live DB, Gemini, and honest rate-limiter status.

---

## Pre-Demo & Shutdown Checklist

- [ ] **Backend started:** `cd backend; .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000`
- [ ] **Frontend started:** `npm --prefix frontend run dev` (from repo root)
- [ ] **Health verified:** `http://127.0.0.1:8000/api/v1/health` returns `"status": "ok"` and `"database_connected": true`
- [ ] **Database intact:** `backend\zeno.db` exists and has verified backups in `backend\` and `backups\`
- [ ] **AI configured (optional):** `GEMINI_API_KEY` set in `backend\.env` (never open `.env` on screen during demo!)
- [ ] **Synthetic demo accounts ready:** Register fresh student/teacher accounts if needed; never show real passwords/emails
- [ ] **Network check:** Internet active if demonstrating live AI Mentor or live RSS news refresh
- [ ] **Browser ready:** Open `http://localhost:5173` at `1366×768` or `1920×1080` (check DevTools mobile view `390×844` if demonstrating responsiveness)
- [ ] **Clean shutdown:** Press `Ctrl+C` in both PowerShell terminals after the demo finishes.
