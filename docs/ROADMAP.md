# SalesSim AI — Upcoming Roadmap

Status: **Planned** (no application code for these items is merged yet).

## 1. Login & Multi-User Account System
**Goal:** Replace the single solo-learner stub with real authentication and per-user data isolation (keeping dormant `org_id` / `role` hooks for future B2B team workspaces).

- `backend/app/models/entities.py` — Add `email`, `password_hash`, and `auth_provider` columns to `User` (keep nullable `org_id` and `role`).
- `backend/app/auth.py` `[NEW]` — Password hashing (`argon2`/`bcrypt`), JWT or `HttpOnly` session cookie helpers, and `get_current_user` dependency.
- `backend/app/api/auth.py` `[NEW]` — `/api/auth/signup`, `/api/auth/login`, `/api/auth/logout`, `/api/auth/me` (+ optional Google OAuth).
- `backend/app/api/system.py`, `products.py`, `sessions.py` — Replace `get_or_create_solo_learner()` with `current_user` scoping so products, sessions, debriefs, credit usage, skill mastery, and streaks are isolated per user.
- `frontend/src/app/login/page.tsx` & `signup/page.tsx` `[NEW]` — Login/signup screens, auth redirect guard, and account menu.

## 2. In-Call Document Sharing & RAG System
**Goal:** Let trainees upload brochures, pricing sheets, SLA/refund PDFs, or ROI case studies (pre-call OR live mid-call) so the AI customer can read and react to them as real evidence.

- `backend/app/models/entities.py` — Add `Document` and `DocumentChunk` tables (linked to `product_id` / optional `session_id`, page/section metadata).
- `backend/app/engines/rag_engine.py` `[NEW]` — PDF text extraction (PyMuPDF + optional Sarvam Vision / Document AI for scanned/Indic PDFs), chunking, and hybrid retrieval (SQLite FTS5 + lightweight embeddings; Postgres `pgvector`-ready).
- `backend/app/api/products.py` — Pre-call document upload/list/delete endpoints on product playbooks.
- `backend/app/api/sessions.py` — Live mid-call `POST /api/sessions/{id}/share-document` endpoint injecting shared docs into the active call.
- `backend/app/engines/disclosure_barrier.py` & `backend/app/prompts/registry.py` — Wrap retrieved chunks inside untrusted `<shared_document>` tags with anti-injection sanitization so docs provide real proof without overriding hidden budgets, purchase gates, or system rules.
- `frontend/src/app/page.tsx` — Attach PDFs/docs in the "Add Your Product" modal.
- `frontend/src/app/call/[sessionId]/page.tsx` — "Share Document" button during a live call with a compact shared-docs indicator.

## 3. Modern, Anti-Slop UI Redesign
**Goal:** Replace generic dark-purple AI gradients, glowing shadows, and stacked pill badges with an intentional, high-craft studio UI (Linear / Raycast / Stripe feel).

- `frontend/src/app/globals.css` & `layout.tsx` — Matte neutral surface palette, crisp 1px hairline borders, single restrained accent color, strong typographic hierarchy, and `tabular-nums` for prices, timers, and skill scores.
- `frontend/src/app/page.tsx` — Streamlined two-column lobby, uncluttered Skill Mastery strip, fast playbook selection, clean call setup.
- `frontend/src/app/call/[sessionId]/page.tsx` — Calm, distraction-free call stage, clear speaker presence, subtle mood gradient indicator, compact Coach Whisper, tactile voice/interrupt dock.
- `frontend/src/app/debrief/[sessionId]/page.tsx` — Editorial, scannable debrief layout with crisp Claim-vs-Reality diff, clean trajectory chart, and inline Sarvam Mayura translation toggle.
