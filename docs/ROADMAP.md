# PitchCraft (SalesSim AI) — Roadmap

## 1. Login & Multi-User Account System — **Shipped**
Two-tier authentication, per-user isolation, admin quota controls, and the 100-credit Sarvam auto-lock are live in production:

- `backend/app/models/entities.py` — `username`, `email`, `password_hash`, `auth_provider`, `access_tier`, `token_version`, daily quota caps, and `sarvam_credit_limit` / `sarvam_credits_reset_at`.
- `backend/app/auth.py` & `backend/app/security.py` — Async PBKDF2-SHA256 (`600k` iters), `HttpOnly; SameSite=Lax; Secure` HS256 JWT cookies, CSRF `Origin` enforcement, rate limiters, and pure-ASGI security headers.
- `backend/app/api/auth.py` — `/api/auth/login`, `/api/auth/logout`, `/api/auth/me`, `/api/auth/change-password`, and `/api/admin/users` (with Enable & Reset credit lock).
- `frontend/src/app/login/page.tsx` & `frontend/src/app/admin/page.tsx` — Login screen, auth redirect guard, and Admin management panel.

## 2. In-Call Document Sharing, RAG Citation Audit & Metric Normalization — **Shipped**
Mid-call PDF/brochure/SLA sharing with Sarvam Document AI parsing, overlapping chunk retrieval, anti-injection `<shared_document>` tagging, Hinglish/word-number/SLA normalization, structured evidence `citations`, and real-time vocal claim verification (`confirmed` / `mismatch` / `referenced`):

- `backend/app/models/entities.py` — `SessionDocument` table (indexed by `session_id` & `user_id`, purged on DPDP delete).
- `backend/app/engines/rag_engine.py` — Chunking, injection delimiter stripping, `<2ms` token/Indian-script/numeric retrieval, Hinglish & word-number normalization (`25k`, `pandrah hazaar`, `99.9% SLA`), and structured `citations` (`spoken_value`, `doc_value`, `filename`, `chunk_idx`, `excerpt`).
- `backend/app/api/sessions.py` — `POST/GET /api/sessions/{id}/documents`, RAG prompt injection, `doc_verification_status` + `doc_verification_detail` returned on `/turn`, SSE `/turn/stream`, and persisted on `trainee` turns, plus `behind_the_curtain.rag_audit` aggregation in debrief.
- `frontend/src/app/call/[sessionId]/page.tsx` & `debrief/[sessionId]/page.tsx` — Live **Share Doc (RAG)** panel with upload, chunk count badges, **Doc Verified ✓ / Doc Mismatch ⚠** citations, and post-call **RAG Groundedness Audit**.

## 3. Methodology Scorecard, Actionable Follow-Up & Sarvam System-1 Persistence — **Shipped**
Framework-grounded coaching, deterministic turn scoring, and post-call actionability:

- `backend/app/engines/skill_progression.py` & `coaching_engine.py` — Deterministic 6-stage **Methodology Scorecard (0–100, S–D Grade)** across SPIN Discovery, Value & Proof Anchoring, LAER Objection Resolution, MEDDIC Authority Alignment, BATNA Margin Defense, and Ethical Closing with turn-level evidence indices, grounded **WhatsApp & Email Follow-Up Recaps** (zero secret leaks), 1-click **Practice Recommended Drill**, and **Sarvam AI Stack Used** badge strip.
- `backend/app/engines/rubric_scorer.py`, `prism_evaluator.py` & `conversation_engine.py` — Persisted **Sarvam Prism System-1** turn scores (`prism_scores`) and `rubric_tags` on completed session transcripts, plus `prior_discovery_turns >= 3` diminishing-returns guard against discovery-spam inflation.
- `backend/app/engines/llm_client.py`, `voice/router.py`, `auth.py`, `api/system.py` & `api/sessions.py` — `LLMRouter.generate_stream` `model_override` forwarding, `json_mode` `response_format` + `<think>` stripping, 2-strike `5xx` cooldown, batched Phase C SSE TTS credit logging (zero per-chunk SQLite writes), `doc_ai_pages` credit weighting (`0.50`/page), all-competitor attribution, and `/api/system/status` `sarvam_telemetry`.

## 4. Multi-Playbook Library, Judge Demo Launcher & Archetype Controls — **Shipped**
Multi-domain showcase playbooks and zero-friction judge walkthrough UX:

- `backend/app/engines/playbooks.py` & `backend/app/api/products.py` — Idempotent seeding of 3 built-in multi-domain playbooks: **RankBoost Live** (EdTech), **FlowSync Ops CRM** (B2B SaaS), and **ShieldPay Smart POS** (FinTech SMB).
- `frontend/src/app/login/page.tsx` & `page.tsx` — Prominent 1-click Guest Demo value card on `/login`, **2-Minute Judge Demo** 1-click launcher on Studio, all **10 Buyer Persona / Archetype** selectors exposed in Call Setup, accurate `Sarvam 105B` badge, live `sarvam_telemetry` counters, and unified `"10 Official Indian Languages + Hinglish & English (12 Modes)"` copy.
- `frontend/src/app/call/[sessionId]/page.tsx` & `lib/audio-recorder.ts` — In-call **Quick Sales Moves** starter chips (with dynamic 40%-off discount test), mid-call `ttsMode` closure fix, and exact-locale browser `speechSynthesis` voice fallback.

## 5. Deep Visual Refresh (Anti-Slop Aesthetic Polish) — **Next**
**Goal:** Build on the shipped Judge Demo, Methodology Scorecard, and RAG Citation Audit flows with an intentional, calm editorial surface system (Linear / Raycast / Stripe feel).

- `frontend/src/app/globals.css` & `layout.tsx` — Matte neutral surface palette, crisp 1px hairline borders, single restrained accent color, strong typographic hierarchy, and `tabular-nums` for prices, timers, and skill scores.
- `frontend/src/app/page.tsx`, `call/[sessionId]/page.tsx` & `debrief/[sessionId]/page.tsx` — Uncluttered editorial spacing across the Studio lobby, calm call stage, and scannable debrief layout.
