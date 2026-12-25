# PitchCraft (SalesSim AI) — Roadmap

## 1. Login & Multi-User Account System — **Shipped**
Two-tier authentication, per-user isolation, admin quota controls, and the 100-credit Sarvam auto-lock are live in production:

- `backend/app/models/entities.py` — `username`, `email`, `password_hash`, `auth_provider`, `access_tier`, `token_version`, daily quota caps, and `sarvam_credit_limit` / `sarvam_credits_reset_at`.
- `backend/app/auth.py` & `backend/app/security.py` — Async PBKDF2-SHA256 (`600k` iters), `HttpOnly; SameSite=Lax; Secure` HS256 JWT cookies, CSRF `Origin` enforcement, rate limiters, and pure-ASGI security headers.
- `backend/app/api/auth.py` — `/api/auth/login`, `/api/auth/logout`, `/api/auth/me`, `/api/auth/change-password`, and `/api/admin/users` (with Enable & Reset credit lock).
- `frontend/src/app/login/page.tsx` & `frontend/src/app/admin/page.tsx` — Login screen, auth redirect guard, and Admin management panel.

## 2. In-Call Document Sharing & RAG System — **Shipped**
Mid-call PDF/brochure/SLA sharing with Sarvam Document AI parsing, overlapping chunk retrieval, anti-injection `<shared_document>` tagging, and real-time vocal claim verification (`confirmed` / `mismatch` / `referenced`):

- `backend/app/models/entities.py` — `SessionDocument` table (indexed by `session_id` & `user_id`, purged on DPDP delete).
- `backend/app/engines/rag_engine.py` — Chunking, injection delimiter stripping, `<2ms` token/Indian-script/numeric retrieval, and vocal claim cross-checker.
- `backend/app/api/sessions.py` — `POST/GET /api/sessions/{id}/documents` + RAG prompt injection + `doc_verification_status` returned on `/turn` and SSE `/turn/stream`.
- `frontend/src/app/call/[sessionId]/page.tsx` — Live **Share Doc (RAG)** panel with upload, chunk count badges, and **Doc Verified ✓ / Doc Mismatch ⚠** status.

## 3. Modern, Anti-Slop UI Redesign
**Goal:** Replace generic dark-purple AI gradients, glowing shadows, and stacked pill badges with an intentional, high-craft studio UI (Linear / Raycast / Stripe feel).

- `frontend/src/app/globals.css` & `layout.tsx` — Matte neutral surface palette, crisp 1px hairline borders, single restrained accent color, strong typographic hierarchy, and `tabular-nums` for prices, timers, and skill scores.
- `frontend/src/app/page.tsx` — Streamlined two-column lobby, uncluttered Skill Mastery strip, fast playbook selection, clean call setup.
- `frontend/src/app/call/[sessionId]/page.tsx` — Calm, distraction-free call stage, clear speaker presence, subtle mood gradient indicator, compact Coach Whisper, tactile voice/interrupt dock.
- `frontend/src/app/debrief/[sessionId]/page.tsx` — Editorial, scannable debrief layout with crisp Claim-vs-Reality diff, clean trajectory chart, and inline Sarvam Mayura translation toggle.
