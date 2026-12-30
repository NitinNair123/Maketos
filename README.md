# PitchCraft — Voice-First AI Sales & Negotiation Coach

![Sarvam AI Stack](https://img.shields.io/badge/Sarvam_AI-11_Products_%7C_105B_%7C_Prism_%7C_Token_Factory_%7C_Saaras_%7C_Dictate_%7C_Bulbul_%7C_Mayura_%7C_Doc_AI_%7C_Samvaad_%7C_Content_Studio_%7C_Cowork_MCP-6366f1)
![Next.js 15.5](https://img.shields.io/badge/Next.js-15.5.31-000000?logo=nextdotjs)
![FastAPI](https://img.shields.io/badge/FastAPI-Python_3.12-009688?logo=fastapi)
![Release](https://img.shields.io/badge/Release-v2.0.0-0ea5e9)
![Tests](https://img.shields.io/badge/Tests-357%20pytest%20%7C%2020%20adversary%20%7C%204%20calibration%20%7C%2020%20node-22c55e)
![CI](https://github.com/NitinNair123/Maketos/actions/workflows/ci.yml/badge.svg)
![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)

> Practice real-world sales, objection handling, and negotiation across **10 official Indian languages + Hinglish & English (12 modes)** against empirically calibrated, autonomous AI buyers — with emotion-driven voices, two-way interrupts, in-call RAG document verification, live coaching hints, voice-dictated CRM notes, spoken AI coach briefings, and native-language debriefs. *(Powered by the SalesSim AI engine, `v2.0.0`.)*

---

## Live Demo & Guest Access

- **Live App:** https://pitchcraft.rezyona.cv *(also available at https://rezyona.cv)*
- **Supervisor Dashboard:** https://pitchcraft.rezyona.cv/team
- **Standalone Web Voice Coach:** https://pitchcraft.rezyona.cv/voice-coach.html
- **Dedicated Cowork MCP:** https://cowork.rezyona.cv/mcp *(authenticated)*
- **Release `v2.0.0`:** https://github.com/NitinNair123/Maketos/releases/tag/v2.0.0 · [`CHANGELOG.md`](CHANGELOG.md)
- **Demo Video (with Real Sarvam Voice, A/V Synced):** https://drive.google.com/file/d/1WSd2lWW7XG2wJRT6DtNJ7tW85tJuwDnt/view?usp=drivesdk
- **Health / Readiness:** https://pitchcraft.rezyona.cv/health/ready
- **1-Click Guest Access:** Click **"Try Demo Account (1-Click Guest)"** on `/login` — or sign in manually with:
  - **Username:** `demo`
  - **Password:** `Demo-PIXKhckN14ullT3T`
  - **Enforced Limits:** `15` calls/day · `80` turns/day · `3,000` TTS chars/day (auto-degrades to browser TTS) · `2` translations/day · `1` custom playbook max · `100`-credit Sarvam auto-lock safety cap.
  - Password changes and `/admin` endpoints are disabled for the shared guest account. Full-API Admin credentials are kept private.

---

## Release History & Shipped Improvements

### Dec 29, 2026 — `v2.0.0` Final Production Release
See [`CHANGELOG.md`](CHANGELOG.md) for the complete release notes.
- **Computational Cognitive Buyer Engine (`cognitive_buyer.py`):** Upgraded buyer psychology beyond static rules with Bayesian belief updates across multi-dimensional buyer beliefs, Prospect-Theory concession modeling, disclosure barrier integration, and empirical calibration across open sales/negotiation corpora.
- **Behavioral Gaming & Retention Engine v2 (`/#rewards`):** Added 6 named ranked tiers (`Bronze Caller` → `Master Closer`), daily practice streaks with multipliers (`1.10×` → `1.50×`) and auto-consumed Streak Freeze Shields (`80` pts), 3 always-visible daily quests, High-Stakes `2×` Boost (`120` pts), 6 unlockable player cards, privacy-safe same-org Weekly/Lifetime leaderboard, and single-turn anti-farming guardrails.
- **Upgraded Supervisor Coaching Tab (`/team`):** Added batched `roster_summary` comparison table, team and per-trainee KPIs, Call Type / Outcome / Language filters, recurring coaching flags, **Copy 1-on-1 Brief**, **Export CSV**, **Assign Next Practice Drill** (`PUT /api/team/drill/{trainee_id}`), quick coaching templates, and note status filtering/deletion — with zero raw transcripts or audio exposed.
- **Full-Duplex WebSocket Voice & Vocal Delivery Coaching (`continuity-v2`):** Shipped real-time bidirectional voice streaming (`/api/sessions/{id}/voice`), Silero VAD v6.3 + Gemini 3.1 Flash-Lite 240s delivery analysis, and standalone **Web Voice Coach** (`/voice-coach.html`), plus dedicated DNS-only authenticated Cowork MCP ingress (`https://cowork.rezyona.cv/mcp`).
- **Experimental / Feature-Flagged Research (Off by Default):** Optional CPU ONNX `speech-student-v1` weights remain bundled behind `ENABLE_SPEECH_STUDENT_MODEL=false` in production; `PitchCraft-v3-LargeScale-Hindi.ipynb` is included as an experimental Colab training notebook (not deployed in live inference).

### Dec 26, 2026
- **Interactive Coaching UI (Red-Pen Markup, Deal Calculator Drawer & Live Status Pill):** Added a slide-over **`Deal Calc`** drawer ([`DealCalculatorDrawer.tsx`](frontend/src/components/DealCalculatorDrawer.tsx)) on Studio & Live Call (Discount %, GST 18%, EMI, ROI Payback); a pulsing bottom-left **Live Status Pill** on active calls; and tactile Debrief interactions — **tilted rubber-stamp badges** (`CLOSED` / `SOLID PITCH` / `NEEDS DRILL` / `CLEAN EXIT` / `HUNG UP`), numbered **red-pen margin badges** linking Mistakes/Rewrites directly to spotlighted transcript turns, **Mark Practiced** crimson strikethrough + **Hear It** playback, a **sticky bottom coaching progress bar** with projected score lift, and an expandable **Who Checked This** provenance card.
- **Voice-Activated Cowork Shared Document Vault ("Hey Cowork"):** Added a dedicated **`Hey Cowork`** wake button inside the Live Call bar and Phone View powered by `backend/shared_docs/` (**7 grounded sales collateral docs** across RankBoost Live, FlowSync Ops CRM, ShieldPay Smart POS, and refund/SLA policy). Saying *"Hey Cowork, please share the pricing doc"* transcribes via Sarvam Saaras v4 (or browser speech), matches the file via [`cowork_vault.py`](backend/app/engines/cowork_vault.py) (`GET /api/cowork/vault/docs`, `POST /api/cowork/sessions/{id}/voice-command`), automatically shares it into **In-Call RAG (`SessionDocument`)**, drafts the Email/WhatsApp/Calendar packet, and notifies the live AI buyer on the call (`173` passing pytest tests).
- **Private In-Call Cowork Action Copilot & Authenticated Remote MCP:** Replaced the public Studio Remote MCP card with a private **Cowork Copilot** sidebar panel inside Live Call (`frontend/src/app/call/[sessionId]/page.tsx`) and a **Cowork — Send Follow-Up** command bar on Debrief (`POST /api/cowork/sessions/{sessionId}/action`, `GET /api/cowork/sessions/{sessionId}/actions`), featuring 1-click quick chips (*Email pricing & SLA*, *WhatsApp recap*, *Schedule 15m demo*), free-text instructions with optional recipient email, 1-click **Open Mail (`mailto:`)**, **Open WhatsApp**, **Download `.ics`**, **Copy**, and live buyer-notification badges (`buyer_notified`), while locking down `/api/cowork/mcp` with authentication.
- **Large-Scale Telephony Calibration (`v2.0.0`):** Expanded empirical negotiation calibration to `v2.0.0` across 4 open datasets — **AIxBlock 92k**, **CaSiNo**, **CraigslistBargains**, and **Sales Transcripts** — tightening real-world telephony pacing, anchor ratios, and walk-away behavior.
- **Cold-Call Telephony Immersion & Phone View UX:** Added `call_type: "cold_call" | "warm_inbound"` (defaulting to **Cold Call** in Studio) with authentic unknown-number pickups across all 12 language modes, 8 randomized Indian mid-day interruption scenarios, a strict Turn `< 2` cold-call disclosure barrier (product name hidden until introduced), client-side Web Audio Indian dual-tone ringback (`400+425 Hz`) and hang-up beeps, toggleable `300–3400 Hz` phone-line comfort noise, a **Phone View** mobile dialer toggle alongside Full Stage, and a 10s dead-air silence check-in.
- **Performance, Compression & Call-Realism Optimization:** Enabled MP3 compression (`audio/mpeg`) for all Sarvam Bulbul TTS models (`6x–8x` smaller SSE payloads), added a bounded 128-entry LRU TTS audio cache (`0 ms` / `0` credits on repeated short phrases), upgraded `AudioPlayerQueue` to a gapless pre-decoded `Blob` queue with strict Object URL cleanup, added 4 composite SQLite indexes, replaced full turn ORM loads in `compute_skill_summary` with a lean 3-column projection plus a bounded 30s TTL cache, added SSE-safe `SafeGZipMiddleware`, tuned dynamic verbosity `max_tokens` (`85`/`130`/`175`), reached **0 Graphify import cycles**, and hardened live call realism (expanded Hinglish disconnect/call-end detection, off-topic/time-wasting patience decay, monotonic emotion gradient, and mood-gated general intelligence).
- **Architecture & Resilience Hardening:** Eliminated all circular imports across the backend (`0` import cycles), modularized large backend/frontend modules (including extracting `StudioVoiceAndCoworkPanel.tsx` and `DebriefIntegrationsCard.tsx` with mount/request-id guards on async bootstraps), bounded session runtime caches to prevent unbounded memory growth, added a global JSON exception handler for consistent API error envelopes, and enforced a CI production build gate (`next build`).
- **10th & 11th Sarvam AI Products — Content Studio (Instant Voice Cloning) & Sarvam Cowork (Action Copilot + Authenticated Remote MCP) + Base Infra Hardening:** Added **Content Studio** (`/api/content-studio/voices`, `/preview`, `DELETE /voices/{id}`) with a compact Studio Call Setup panel to clone custom buyer voices (10–15s audio clip), select/delete saved voices, and pin `custom_voice_id` on new calls; added **Sarvam Cowork** with a private in-call & debrief **Action Copilot** (`/api/cowork/sessions/{sessionId}/action`, `/actions`) plus a locked-down authenticated Remote MCP JSON-RPC 2.0 server (`/api/cowork/manifest`, `/api/cowork/mcp` with 4 tools: `get_skill_mastery`, `get_latest_debrief`, `get_followup_recap`, `recommend_next_drill`); upgraded Studio stack telemetry to **11 Active** (`content_studio_ops`, `cowork_mcp_calls`); and hardened base infrastructure with **SQLite WAL mode** (`synchronous=NORMAL`, `busy_timeout=15000`), SSE-safe **`RequestBodySizeLimitMiddleware`** (`413 Payload Too Large`), and enriched `/health/ready` (`db_journal_mode`, `uptime_seconds`).
- **Core Sarvam Voice Agents (Samvaad) Handoff & Spoken Coach Briefing:** Promoted Samvaad into a core product loop across both **Studio** and **Debrief** — every completed call debrief now generates a deterministic **`voice_agent_handoff`** (`coach_script`, `focus_skill`, `drill_title`, `webhook_tools`), `POST /api/voice-agents/webhook` now serves **`get_latest_debrief`** alongside `get_recommended_drill` and `list_playbooks`, and the new **`POST /api/voice-agents/coach-briefing`** powers 1-click **Voice Coach Briefing** on Studio and **Play Spoken Coach Debrief** on `/debrief/[sessionId]` (zero paid credits in Browser/Silent mode; **`104` passing pytest tests**).
- **9th Sarvam AI Product — Sarvam Voice Agents (Samvaad):** Added HMAC-verified webhook tools & lifecycle hooks ([`samvaad_agent.py`](backend/app/engines/samvaad_agent.py), [`voice_agents.py`](backend/app/api/voice_agents.py): `/api/voice-agents/blueprint`, `/api/voice-agents/webhook`, `/api/voice-agents/dispatch`), live **Coach Webhook** tester & **Copy Agent Blueprint** controls on `/debrief/[sessionId]`, **`Sarvam AI Stack · 9 Active`** strip with `voice_agent_events` telemetry on Studio, and **`103` passing pytest tests**.
- **8th Sarvam AI Product — Sarvam Dictate (`POST /v2/dictate`):** Added **Voice-Dictated Post-Call CRM Notes** on `/debrief/[sessionId]` ([`dictate_engine.py`](backend/app/engines/dictate_engine.py), `POST /api/sessions/{id}/debrief/dictate`), turning short spoken reflections into clean, filler-free CRM notes across `auto` + 10 Indian languages + Hinglish/English with raw-vs-formatted diff, copy button, live `dictate_requests` telemetry on Studio (**8 Active**), and **`100` passing pytest tests**.
- **9 → 10 Official Indian Languages (+ Hinglish & English = 12 Modes):** **9 official Indian languages** were supported earlier (`Hindi`, `Tamil`, `Telugu`, `Kannada`, `Bengali`, `Marathi`, `Gujarati`, `Malayalam`, `Punjabi`), and **10 official Indian languages** are supported **now** after adding **Odia (`od-IN` · ଓଡ଼ିଆ)** end-to-end across STT (`saaras:v4`), LLM (`sarvam-105b-conversations`), TTS (`bulbul`), Mayura translation (`mayura:v1`), and the visible 4×3 Studio language grid.
- **Production-Readiness Hardening (`8379d81`, merged from `feat/production-readiness`):** Upgraded password hashing to **Argon2id** (`argon2-cffi`, OWASP params) with seamless PBKDF2-to-Argon2id rehash on login; added SSE-safe **`ObservabilityMiddleware`** (`X-Request-ID`, `Server-Timing`, structured JSON logs & live rolling `p50`/`p95`/`p99` `latency_metrics` on `/api/system/status` — verified live at `p50 = 9.8 ms`, `p95 = 29.5 ms`, `0` 5xx); added **`Idempotency-Key`** deduplication on `POST /api/sessions` (60s TTL) and **`GET /api/sessions?limit=&offset=`** pagination; upgraded Debrief loading to structured **skeleton loaders**; and scheduled **daily automated SQLite backups** (`0 3 * * *` cron, 7-day retention).
- **Clean Production UX & Guest Quotas (`5e5960a`, `706b9c2`):** Streamlined the UI for production use, kept 1-click **Instant Guest Access** (`15` calls/day · `80` turns/day with `100`-credit Sarvam auto-lock), and verified live end-to-end with 2 parallel browser agents (**98/98** pytest tests, **20/20** adversary sweeps, **4/4** calibration guardrails, `0` TS errors).
- **Voice-Synced Demo Video & Multi-OS Setup (`b8d3a1f`):** Updated the demo link to `Updated Demo.mp4` (A/V-synced with real Sarvam Bulbul Fast & Expressive voice audio) and added a step-by-step **Windows / macOS / Linux installation guide** with troubleshooting.

### Dec 25, 2026
- **General Conversational Intelligence (80/20 Sales Focus):** Added grounded everyday intelligence (`=== GENERAL INTELLIGENCE & EVERYDAY CONVERSATION ===` in `SPEAKER_SYSTEM_TEMPLATE` and rapport-aware `closing_permission` in `disclosure_barrier.py`) so buyers handle brief small talk, analogies, humor, and real-world Indian context like sharp adults, then steer naturally back to the call — without forcing objections during pure rapport or weakening anti-sycophancy/secret-leak guards (**95 passing pytest tests**).
- **Human-Realism, Anti-Spam Hang-Up & Disconnect Sync (`tests/test_human_realism_and_hangup.py`):** Diagnosed live call `28cff039` and fixed 5 core behavioral gaps — rude dismissals (`"get lost"`, `"dafa ho"`, etc.) and explicit call-end commands (`"cut"`, `"kall rakh"`, `"hang up"`) now immediately end the call; 3 consecutive verbatim repeats trigger anti-spam hang-up and short-circuit rubric credit rewards; spoken customer disconnect lines now flip `deal_outcome="hung_up"` in DB so buyers never ghost-resurrect; 2nd polite walk-away closes cleanly on any buyer (including matching `"may not be the right fit"`); and `SPEAKER_SYSTEM_TEMPLATE` now prioritizes common-sense human reactions over the product objection checklist (**94 passing pytest tests**).
- **Methodology Scorecard (0–100, S–D Grade) & Anti-Spam Guard:** Added a deterministic 6-stage scorecard (**SPIN Discovery**, **Value & Proof Anchoring**, **LAER Objection Resolution**, **MEDDIC Authority Alignment**, **BATNA Margin Defense**, and **Ethical Closing**) with turn-level evidence indices, persisted **Sarvam Prism System-1** turn scores & `rubric_tags` on call transcripts, and a diminishing-returns guard (`prior_discovery_turns >= 3`) preventing discovery-spam trust inflation.
- **Actionable Post-Call Follow-Up, Next Drill & RAG Groundedness Audit:** Added grounded **WhatsApp & Email Follow-Up Recap** artifacts (zero secret numbers leaked), a 1-click **Practice Recommended Drill** launcher directly from `/debrief/[sessionId]`, a structured **RAG Groundedness Audit** (`behind_the_curtain.rag_audit`), and a **Sarvam AI Stack Used** summary strip.
- **Multi-Domain Built-In Playbooks & Guest UX:** Added **FlowSync Ops CRM** (B2B SaaS) and **ShieldPay Smart POS** (FinTech SMB) alongside **RankBoost Live** (EdTech), all **10 Buyer Persona / Archetype** selectors exposed in Call Setup, **Quick Sales Moves** in-call starter chips (with dynamic 40%-off discount gate test), a prominent 1-click guest login card on `/login`, unified **"10 Official Indian Languages + Hinglish & English (12 Modes)"** copy, and exact-locale browser `speechSynthesis` voice fallback.
- **Sarvam AI Depth & Real-Time Reliability:** Fixed `LLMRouter.generate_stream` `model_override` forwarding, `json_mode` `response_format` + `<think>` stripping + prose JSON extraction, 2-strike `5xx` cooldown + runtime `sarvam_telemetry` counters on `/api/system/status`, Studio `Sarvam 105B` badge accuracy, mid-call `ttsMode` closure sync, all-competitor attribution, `doc_ai_pages` credit weighting (`0.50`/page), Hinglish/word-number/SLA RAG metric normalization with structured `citations`, and batched Phase C TTS credit logging in SSE streaming (zero per-chunk SQLite write transactions).
- **Hardened Zero-Credit Verification (`tests/test_methodology_and_upgrades.py`):** Added deterministic `auth_helpers.py` seeded account state resets and **11 new zero-credit tests** bringing the backend suite to **85 pytest tests** (all green without consuming paid Sarvam voice credits).
- **7 Sarvam AI Products Live-Verified & UI Badges (`2ee0233`, `7e25465`):** Wired **Sarvam Token Factory (`glm5.3-flash`)** for structured JSON debriefs, brochure extraction & onboarding Q&A; hardened **Sarvam Prism (`sarvam-prism`, `POST /v2/systemone`)** System-1 evaluation & prompt-injection guard; added the **Sarvam AI Stack · 7 Active** strip on Studio and **Sarvam Prism System-1 · Guard Active** badge on Live Call; refreshed Studio screenshot (`docs/screenshots/studio-languages.png`).
- **Voice Realism, Pacing & Latency Fix (`297a4fc`):** Eliminated repetitive sigh tags across chunks, lifted prosody pace floor (`1.00–1.16`), tuned chunking (`5` words Fast / `10` words Expressive), and defaulted to **Fast** (`bulbul:v4-flash`) for snappy live calls while keeping **Expressive** (*Sarvam's latest TTS model*) 1-click switchable.
- **Expanded from 9 official Indian languages earlier to 10 official Indian languages now (+ Hinglish & English = 12 Modes) & Demo Video Uploaded (`cda9819`, `b2550ab`):** Added **Odia (`od-IN` · ଓଡ଼ିଆ)** as the 10th official Indian language end-to-end (STT, LLM, TTS, Mayura debrief translation, 4×3 Studio chip grid) and uploaded the full walkthrough **Demo Video** (Google Drive link above).
- **Sarvam Prism System-1 Evaluator & 1-Click Guest Demo Login (`87b1735`, `04bdb3c`):** Integrated `POST /v2/systemone` (`sarvam-prism`) and added a 1-click **"Try Demo Account (1-Click Guest)"** button on `/login` respecting daily quotas and the 100-credit Sarvam auto-lock.
- **In-Call Document Sharing & RAG Vocal Claim Verification (`0c77542`):** Added live PDF/TXT sharing mid-call with `<2ms` chunk retrieval and real-time **`Doc Verified ✓`** / **`Doc Mismatch ⚠`** badges against spoken trainee claims (`v2.4.0-rag-document-verification`).
- **Sarvam Document AI Brochure Ingestion & Visible Language Grid (`1fe8f49`, `98cb784`):** Added `doc-ai/v1` PDF brochure parsing into Studio *Add Your Product*, replaced the hidden language dropdown with a visible language chip grid, and added live production screenshots.
- **Empirical Calibration & Automated CI (`cfe98a3`, `a0c26e5`, `09792a1`, `791adca`):** Calibrated negotiation mechanics from 3 open datasets (`craigslist_bargains`, `casino`, `sales-transcripts`), added 4/4 replay-divergence guardrails, and shipped green GitHub Actions CI (`20/20` adversary sweeps + frontend `tsc --noEmit`).

---

## Visual Tour

### 1. Studio — 10 Official Indian Languages + Hinglish & English, 5-Skill Mastery & Playbook Setup
All **10 official Indian languages** (`Hindi`, `Tamil`, `Telugu`, `Kannada`, `Bengali`, `Marathi`, `Gujarati`, `Malayalam`, `Punjabi`, `Odia`) plus **Hinglish** and **English (India)** are visibly selectable right on the Studio dashboard, alongside the **5-Skill Sales Mastery Matrix**, **Voice Coach Briefing (Samvaad)**, **Expressive / Fast** TTS mode toggle, and **Sarvam Document AI** brochure uploader inside *Add Your Product*.

![PitchCraft Studio Dashboard with All Languages](docs/screenshots/studio-languages.png)

### 2. Live Call Stage — Autonomous Buyer, Coach Whisper & Two-Way Barge-In
Real-time SSE streaming with speculative micro-pause pre-warming (`TTFA ~130–260ms`), qualitative **Coach Whisper**, CRM Lead Info rail with **Self-Memory Active**, and live 12-state mood tracking.

![PitchCraft Live Call Stage](docs/screenshots/live-call.png)

### 3. Behind-the-Curtain Debrief — Hidden Reality vs. Claims & 1-Click Mayura Translation
After every call, inspect *What You Did Well*, *Mistakes & Missed Opportunities*, *What You Could Have Said Instead*, the *Claim vs. Hidden Reality* diff, psychology trajectory chart, **Dictate Post-Call CRM Notes**, **Play Spoken Coach Debrief (Samvaad)**, and 1-click native translation via **Sarvam Mayura v1**.

![PitchCraft Behind-the-Curtain Debrief](docs/screenshots/debrief-curtain.png)

---

## 2-Minute Product Walkthrough

1. Go to **https://pitchcraft.rezyona.cv/login** and click **"Try Demo Account (1-Click Guest)"** (or enter `demo` / `Demo-PIXKhckN14ullT3T`).
2. On **Studio (`/`)**, inspect the **5-Skill Mastery Matrix**, click **Voice Coach Briefing** for a spoken Samvaad warm-up on your next recommended drill, pick from **10 official Indian languages + Hinglish & English (12 modes)**, choose across 3 built-in multi-domain playbooks (**RankBoost Live** EdTech, **FlowSync Ops CRM** B2B SaaS, **ShieldPay Smart POS** FinTech SMB) or create a custom product, pick any of the **10 Buyer Persona / Archetypes**, and toggle **Expressive** vs **Fast** TTS mode.
3. Click **Start Voice Call** (select **Browser 0 API credits** for instant free testing, or **Sarvam AI** for live voice within the guest quota).
4. During the **Live Call (`/call/[sessionId]`)**:
   - Notice the buyer starts guarded with a pinned voice, hidden budget, and live **Coach Whisper**.
   - Use the **Quick Sales Moves** chips above the input bar (or speak freely) to test *Discovery Question*, *Proof & Refund Guarantee*, a dynamic *40%-Off Discount Gate*, or *Polite Disqualify* — watch trust drop and the close gate stay locked on premature price slashing.
   - Try interrupting mid-sentence — polite clarifications stay calm, abrupt cuts lower patience.
   - Observe SSE token streaming with speculative micro-pause pre-warming (`TTFA ~130–260ms` in live browser QA).
   - Expand **Share Doc (RAG)** in the sidebar, upload a brochure/pricing sheet (`.pdf` or `.txt`), speak a matching or contradictory claim aloud (including Hinglish/word-numbers and SLA terms), and watch the live **`Doc Verified ✓`** / **`Doc Mismatch ⚠`** check with structured **citations** (`spoken_value` vs `doc_value` + `filename`).
5. Click **End Call** to open the **Behind-the-Curtain Debrief (`/debrief/[sessionId]`)**:
   - Inspect the **Methodology Scorecard (0–100, S–D Grade)** across 6 stages (SPIN, Value, LAER, MEDDIC, BATNA, Ethical Closing) with turn-level evidence indices and the **Sarvam AI Stack Used** strip.
   - Use **Dictate Post-Call CRM Notes** (Record Voice Note or Upload Audio) to convert spoken reflections into clean CRM notes via **Sarvam Dictate**.
   - Use the **Sarvam Voice Agents (Samvaad)** card to click **Play Spoken Coach Debrief**, **Test Coach Webhook** (`get_latest_debrief`), or **Copy Agent Blueprint**.
   - Review *What You Did Well*, *Mistakes & Missed Opportunities*, *What You Could Have Said Instead*, the *Claim vs. Hidden Reality* diff table, **RAG Groundedness Audit**, psychology trajectory chart, and per-turn `rubric_tags` in the transcript.
   - Copy grounded **WhatsApp & Email Follow-Up Recaps** or click **Practice Recommended Drill →** to launch a targeted next call.
   - Translate the coaching report in 1 click across **10 official Indian languages** (including Odia) via **Sarvam Mayura v1** (cached per language after the first click).
   - Test **Retry from any turn** (isolated practice branch) or **Follow-Up Call (3 Days Later)** (cross-call memory).
   - Click **Delete Session → Delete Permanently** to verify 1-click DPDP purge (`404`).
6. Track progress in **Behavioral Gaming & Retention (`/#rewards`)**: climb **6 ranked tiers** (`Bronze Caller` → `Master Closer`), keep **daily practice streaks** with multipliers & **Streak Freeze Shields**, claim **3 daily quests**, arm a **High-Stakes 2× Boost**, unlock **6 player cards**, and compare standings on the privacy-safe org leaderboard.
7. Open **Deal Calc** from Studio or Live Call to model discounts, 18% GST, EMI, and ROI payback mid-negotiation — and say **"Hey Cowork"** (or tap the button) during a call to share grounded docs from the shared vault (`backend/shared_docs/`).
8. **Private/assigned accounts only:** Visit **Supervisor (`/team`)** to review team KPIs, filter calls by type/outcome/language, spot recurring coaching flags, copy a 1-on-1 brief, export CSV, or assign the next practice drill (with zero raw transcripts or audio exposed), and try the standalone **Web Voice Coach** at **`/voice-coach.html`**.

---

## Why This Exists

New sales reps, founders, counselors, and freelancers usually learn by burning real leads on live phone calls. **PitchCraft** turns that into a safe, repeatable skill-building loop: pitch realistic Indian prospects who have hidden budgets, competitor bluffs, past bad experiences, personal memories, and real walk-away patience — then inspect *what they were actually thinking behind the curtain*.

---

## Powered by Sarvam AI

| Layer | Sarvam Model / API | How PitchCraft Uses It |
| :--- | :--- | :--- |
| **Conversational Brain (LLM)** | `sarvam-105b-conversations` | Primary real-time prospect dialogue with SSE token streaming and Groq/Gemini/offline fallback |
| **Inference Stack (Token Factory)** | `glm5.3-flash` (`POST /v2/chat/completions`) | Powers structured JSON coaching debriefs, brochure field extraction, and guided onboarding Q&A alongside `x-session-affinity` KV caching |
| **System-1 Evaluator (Sarvam Prism)** | `sarvam-prism` (`POST /v2/systemone`) | Calibrated `noul`/`choice` probabilities for turn-by-turn sales rubric scoring, objection resolution, stakeholder alignment & prompt-injection defense ([`prism_evaluator.py`](backend/app/engines/prism_evaluator.py)) |
| **Speech-to-Text (STT)** | `saaras:v4` (`POST /speech-to-text`) | `mode="codemix"` / `"transcribe"` across 12 language modes (10 official Indian + Hinglish & English) with `ffmpeg` 16 kHz mono WAV normalization and dynamic `keyterms` |
| **Text-to-Speech (TTS)** | `bulbul:v4-flash` + optional **Sarvam's latest TTS model** (`bulbul:v3` fallback) | Pinned persona voices per customer with emotion-driven prosody (`pace`, `pitch`, `loudness`, `temperature`), parallel ordered FIFO audio chunking, and 60s failure cooldowns |
| **Translation** | `mayura:v1` (`POST /translate`) | 1-click native-language translation of the post-call coaching debrief across 10 official Indian languages, cached per session/language |
| **Document AI** | `doc-ai/v1` (`POST /doc-ai/v1/job/parse`) | Parse uploaded PDF brochures, images, or pricing sheets into structured Markdown to auto-fill custom product playbooks ([`document_ai.py`](backend/app/engines/document_ai.py)) |
| **Dictate (Post-Call Notes)** | `dictate-v1` (`POST /v2/dictate`) | Turns post-call spoken reflections (up to 30s) into clean, filler-free CRM notes with raw-vs-formatted comparison across `auto`, Hinglish, English & 10 Indian languages ([`dictate_engine.py`](backend/app/engines/dictate_engine.py)) |
| **Voice Agents (Samvaad)** | `samvaad-webhook-v1` (`/api/voice-agents/*`) | Core pre-call & post-call coaching loop: automatic debrief **`voice_agent_handoff`**, **`POST /api/voice-agents/coach-briefing`** spoken briefing, ready-to-import Samvaad blueprint, HMAC-verified webhook tools (`on_start`, `get_latest_debrief`, `get_recommended_drill`, `list_playbooks`, `on_end`), and outbound/web coach session dispatch ([`samvaad_agent.py`](backend/app/engines/samvaad_agent.py)) |
| **Content Studio (Voice Cloning)** | `voices-clone-v1` (`/api/content-studio/*`) | Instant Voice Cloning from 10–15s audio samples to create, preview, delete, and pin custom buyer voices (`custom_voice_id`) per call with seamless fallback to standard Bulbul TTS ([`content_studio.py`](backend/app/engines/content_studio.py)) |
| **Cowork (Action Copilot & Auth MCP)** | `cowork-mcp-v1` (`/api/cowork/*`) | Private in-call & post-call Action Copilot (`/api/cowork/sessions/{id}/action`, `/actions`) for grounded Email (`mailto:`), WhatsApp, and Calendar (`.ics`) dispatches with live buyer notifications, plus a locked-down authenticated Remote MCP JSON-RPC 2.0 server (`/api/cowork/mcp`, 4 tools) ([`cowork_mcp.py`](backend/app/engines/cowork_mcp.py)) |

> **Preview Access Note:** Optional support for **Sarvam's latest TTS model** is built in via a private environment variable (`SARVAM_TTS_BETA_MODEL` in your local `.env`), leaving it disabled by default in the public repository with seamless fallback to `bulbul:v4-flash` → `bulbul:v3`. Users can switch anytime between **Expressive** (*Sarvam's latest TTS model*) and **Fast** (`bulbul:v4-flash`, lower latency) right from Call Setup or mid-call.

---

## Key Features

### 1. Adaptive Sales Tutor & Methodology Scorecard
- **6-Stage Methodology Scorecard (0–100, S–D Grade):** Deterministic framework scoring across **SPIN Discovery**, **Value & Proof Anchoring**, **LAER Objection Resolution**, **MEDDIC Authority Alignment**, **BATNA Margin Defense**, and **Ethical Closing** with turn-level evidence indices, persisted **Sarvam Prism System-1** turn scores & `rubric_tags`, and a diminishing-returns guard against discovery-spam inflation.
- **5-Skill Sales Mastery Matrix & Recommended Drill:** Tracks *Discovery & Listening*, *Value Framing*, *Objection & Misconception Handling*, *Price & Margin Defense*, and *Ethical Qualification & Closing* (`0–100`), plus practice streaks, level progression, and 1-click **Practice Recommended Drill** directly from Debrief or Studio.
- **Spoken AI Coach Handoff (Samvaad):** Every debrief generates a `voice_agent_handoff` script powering 1-click **Voice Coach Briefing** on Studio and **Play Spoken Coach Debrief** on Debrief, plus an HMAC-verified webhook API (`get_latest_debrief`, `get_recommended_drill`, `list_playbooks`).
- **Actionable Follow-Up Artifacts & RAG Groundedness Audit:** Grounded **WhatsApp & Email Follow-Up Recaps** (zero secret numbers leaked), **RAG Groundedness Audit** (`rag_audit`) aggregating confirmed/mismatched vocal claims with structured citations, and a **Sarvam AI Stack Used** summary strip.
- **In-Call Coach Whisper & Quick Sales Moves:** Toggleable 1-line live learning cue (`Coach: ON/OFF`) that stays strictly qualitative (never leaking hidden customer secrets), paired with 1-click **Quick Sales Moves** chips to test discovery, proof/refund, dynamic 40%-off discount suspicion, or polite disqualification.
- **4-Part "Behind the Curtain" Debrief:** *What You Did Well*, *Mistakes & Missed Opportunities*, *What You Could Have Said Instead* (with chronology & grounding rules), and the *Claim vs. Hidden Reality* diff table + turn-by-turn trajectory chart — translatable across 10 official Indian languages via **Sarvam Mayura**.

### 2. Multi-Domain Playbooks & Empirically Calibrated Buyers
- **3 Built-In Multi-Domain Playbooks:** Ships with **RankBoost Live** (EdTech, `₹25,000`), **FlowSync Ops CRM** (B2B SaaS, `₹60,000`), and **ShieldPay Smart POS** (FinTech SMB, `₹18,000`) plus custom Document AI brochure ingestion.
- **Large-Scale Telephony Calibration (`v2.0.0`, `v2.4.0-rag-document-verification`):** Benchmarks extracted via [calibrate_from_datasets.py](backend/scripts/calibrate_from_datasets.py) into [calibration_profile.json](backend/app/engines/calibration_profile.json) from four open human-to-human datasets:
  - **AIxBlock 92k** — large-scale telephony pacing and turn-taking dynamics.
  - `stanfordnlp/craigslist_bargains` (597 validation dialogues) — anchor ratio `0.85×`, accepted deal ratio `0.844×`, walk-away rate `17.2%`.
  - `kchawla123/casino` (200 dialogues) — median `13` turns, cooperative vs. non-cooperative satisfaction tracking.
  - `gwenshap/sales-transcripts` (200 transcripts) — median rep turn `32w` (`p90 = 46w`), setting the empirical **monologue threshold at `50` words**.
- **10 Selectable Buyer Archetypes × 15 Indian Personas:** All 10 archetypes (`bargain_hunter`, `quality_skeptic`, `committee_deferrer`, `status_quo_loyalist`, `friendly_time_waster`, `hostile_cold_call`, `analytical_comparer`, `burned_past_buyer`, `urgent_switcher`, and `unconvertible_already_enrolled`) are selectable directly in Studio Call Setup.
- **Anti-Sycophancy `ConvictionFlags` Gate:** Convertible buyers cannot agree to buy until `need_discovered`, `value_proven`, `objections_resolved`, `price_accepted`, `authority_aligned`, `risk_addressed` (for hard buyers), and `trainee_turns_completed >= 2` are all satisfied — now paired with the **Computational Cognitive Buyer Engine** below so conviction can both build continuously *and* decay on contradictions.
- **Computational Cognitive Buyer Engine ([`cognitive_buyer.py`](backend/app/engines/cognitive_buyer.py)) — Beyond Rigid Rule Checklists:** PitchCraft keeps hard deterministic safety barriers (`hard_budget_cap`, `unconvertible_bad_fit`, external approval veto, zero secret leaks) while replacing sticky forever-`True` checkboxes with four cognitive-science mechanisms (`<1ms` pure Python, zero extra voice latency):
  1. **Bayesian POMDP Belief-State Updating ($\mu_i, \sigma_i$):** Tracks continuous expected belief and epistemic uncertainty across `need_alignment`, `value_certainty`, `risk_safety`, and `price_fairness`, fed directly by **all raw continuous Sarvam Prism System-1 probabilities (`0.0–1.0`)** and in-call RAG verification (`confirmed` collapses uncertainty; `mismatch` or exaggerated guarantees spike doubt and **unlatch** `risk_addressed` / `value_proven`, relocking the close gate).
  2. **Kahneman Prospect Theory ($\lambda$ Loss Aversion) & Multi-Attribute Utility (MAUT):** Evaluates net subjective utility relative to the buyer's status-quo reference point with archetype-specific weights and loss-aversion coefficients (`burned_past_buyer` $\lambda = 2.85$ vs. `urgent_switcher` $\lambda = 1.55$), **Peak-End memory weighting**, and a **Drift-Diffusion commitment threshold** — allowing realistic compensatory trade-offs (e.g., an urgent buyer closing on strong ROI + advisor credibility) without bypassing hard vetoes.
  3. **Bayesian Theory of Mind (ToM) & Costly Honesty Signaling:** Maintains a posterior $P(\text{Trusted Advisor} \mid \text{utterances})$ updated in log-odds space. Candid transparency (admitting fit boundaries or limitations) triggers `demonstrated_costly_honesty` and builds rapid trust; fake scarcity, RAG mismatches, and exaggerated guarantees collapse credibility.
  4. **Dual-Process System-1 / System-2 Cognitive Load Gating:** Driving, occupied, or friction-overloaded prospects enter `system1_overloaded`, attenuating positive belief gains from dense analytical monologues (`>= 38` words) by `65%` until the caller respects their time and earns `system2_analytical` attention. Includes vocal hesitation coupling when shaky price delivery shakes `price_fairness` certainty.
- **Hard-Buyer Objection Persistence & All-Competitor Attribution:** `hard_convertible` prospects track `objection_progress` and keep an objection open after a single bare proof hit unless paired with empathy/risk-reversal or addressed twice; all playbook competitors are attributed during fast-turn signal parsing.
- **3-Price Reservation Logic & Cross-Chunk Leak Barrier:** Synchronous parser (`<5ms`) catches English/Hindi/code-mixed numbers (`"18k"`, `"pandrah hazaar"`, `"half price"`); `SanitizedSpeakerPromptState` + rolling-tail cross-chunk sanitization prevent hidden budgets, meta-leaks, or premature-buy phrases from reaching the caller.
- **12-State Mood Gradient & Two-Way Interrupts:** Smoothly shifts across `done_hanging_up` → `convinced_and_engaged`, driving both dialogue cadence and Sarvam Bulbul voice prosody. Trainee interrupts are graded (`polite` / `neutral` / `abrupt`), mutually exclusive with customer monologue cut-ins.
- **Persona Self-Memory, Follow-Ups & Retry Branching:** Consistent personal dossiers across turns, **Day +3 Follow-Up** cross-call memory, and isolated **Retry from any turn** branching.

### 3. Low-Latency Voice Pipeline & Sarvam AI Reliability
- **Speculative Micro-Pause Pre-Warming & Batched SSE Credit Accounting:** Starts LLM token generation on trainee micro-pauses (`>= 4` words) before end-of-turn submission (`speculative_hit: true` verified live, `TTFA ~130–260ms`), while batching SSE TTS credit logging into a single Phase C write (zero per-chunk SQLite writes).
- **Parallel Ordered TTS Pipelining & Exact-Locale Browser Fallback:** Concurrent chunk synthesis drained in strict FIFO order with `SentenceChunker` (`5` words Fast / `10` words Expressive) supporting price decimals and Devanagari `।`, plus exact-locale browser `speechSynthesis` voice matching (`ta-IN`, `hi-IN`, etc.) when running in 0-credit Browser mode.
- **Router Hardening & Live Telemetry:** `LLMRouter.generate_stream` `model_override` forwarding, `json_mode` `response_format` + `<think>` stripping + prose JSON extraction, 2-strike `5xx` cooldown alongside `401/403/429`, `doc_ai_pages` credit weighting (`0.50`/page), runtime `sarvam_telemetry` on `/api/system/status`, 20s HTMLAudio safety timer, 25s SSE read-stall watchdog, 30s default `apiFetch` timeout, and React App Router error boundaries.

### 4. 10 Official Indian Languages + Hinglish & English (12 Modes) End-to-End
`Hindi` · `Tamil` · `Telugu` · `Kannada` · `Bengali` · `Marathi` · `Gujarati` · `Malayalam` · `Punjabi` · `Odia` + `Hinglish` · `English (India)` — with native greetings, language-safe friction anchors, code-mixed phone cadence, regional persona city affinity, pinned Sarvam voices, and 1-click Mayura debrief translation.

### 5. Supervisor / Senior Coaching Tab (`/team`)
- **Batched Roster Analytics:** `roster_summary` comparison table with team and per-trainee KPIs.
- **Filters & Recurring Flags:** Filter by Call Type, Outcome, and Language, plus a recurring coaching flags panel.
- **Coaching Workflows:** **Copy 1-on-1 Brief**, **Export CSV**, **Assign Next Practice Drill** (`PUT /api/team/drill/{trainee_id}`, `POST /api/team/drill/complete`), quick coaching templates, and note status filtering/deletion (`DELETE /api/team/notes/{note_id}`).
- **Privacy-First by Design:** Shows coaching summaries and metrics only — zero raw transcripts or call audio exposed.

### 6. Behavioral Gaming & Retention Engine v2 (`/#rewards`)
Account-local, nonmonetary progression engine (`backend/app/api/rewards.py`, `frontend/src/components/Rewards.tsx`) tied to completed, non-branch calls:
- **Scoring & Idempotency:** Each completed call awards points equal to its server-computed `methodology_scorecard.overall_score`, plus **+15** for scoring `80+` and **+10** for beating your personal best. Receipts are persisted inside the session's unique debrief under the session lock, so reloading or rescoring a call never awards points twice.
- **Anti-Farming Rule:** Calls with fewer than **two distinct trainee turns** (`distinct_turns()`) earn **10%** of their methodology score and cannot trigger streaks, quests, boosts, bonuses, or challenge wins. Practice retry branches earn `0` points.
- **Ranked Tiers (lifetime XP — spending never lowers rank):** `Bronze Caller` (`0+`), `Silver Closer` (`250+`), `Gold Negotiator` (`700+`), `Platinum Rainmaker` (`1,500+`), `Diamond Executive` (`3,000+`), and `Master Closer` (`5,500+`).
- **Daily Practice Streaks & Multipliers:** Consecutive qualifying practice days grow your streak multiplier (`1.10×` on days 2–3, `1.20×` on days 4–6, `1.35×` on days 7–13, `1.50×` on days 14+). **Streak Freeze Shields** (`80` pts, max 3) automatically protect your streak if you miss 1 day.
- **Daily Quests (1-click idempotent claim):** `Complete 2 qualifying calls today` (**+40** pts), `Score 75+ on a qualifying call today` (**+50** pts), and `Close a deal or lock a follow-up today` (**+45** pts) via `POST /api/rewards/quests/{quest_id}/claim`.
- **High-Stakes 2× Boost (`120` pts, max 3):** Arm before a call (`POST /api/rewards/boost/arm`). Score `70+` to double your technique points; score below `70` and the boost is spent.
- **6 Unlockable Player Cards & 3-Win Challenges:** `Rising star` (`0` pts, Discovery `48+`, **+20**), `Proof builder` (`60` pts, Value `60+`, **+30**), `Deal maker` (`150` pts, Margin `80+`, **+50**), `Orbit legend` (`350` pts, Objections `80+`, **+80**), `Apex closer` (`650` pts, Closing `82+`, **+120**), and `Titan rainmaker` (`1,200` pts, Margin `88+`, **+200**).
- **Privacy-Safe Org Leaderboard (`GET /api/rewards/leaderboard`):** Same-org weekly and lifetime standings showing names, ranks, streaks, and points only — zero call scores or transcripts exposed.

### 7. Hands-Free `"Hey Cowork"` Vault & Dedicated MCP
- **Shared Collateral Vault:** Grounded product brochures, pricing sheets, and SLA docs in `backend/shared_docs/` accessible verbally via **"Hey Cowork"** (`GET /api/cowork/vault/docs`, `POST /api/cowork/sessions/{id}/voice-command`). Matched files are injected straight into in-call RAG and announced to the live AI buyer.
- **Private Action Copilot & Remote MCP:** Authenticated Remote MCP JSON-RPC 2.0 server at `https://cowork.rezyona.cv/mcp` (`get_skill_mastery`, `get_latest_debrief`, `get_followup_recap`, `recommend_next_drill`) alongside Email (`mailto:`), WhatsApp, and Calendar (`.ics`) follow-up drafting inside Live Call and Debrief.

### 8. Full-Duplex WebSocket Voice & Vocal Delivery Coaching (`continuity-v2`)
- **Bidirectional Streaming & Standalone Voice Coach:** Low-latency WebSocket voice streaming (`/api/sessions/{id}/voice`) with barge-in support alongside SSE streaming, plus the standalone **Web Voice Coach** at `/voice-coach.html`.
- **Hybrid Delivery Analysis (`continuity-v2`):** Consented calls send up to 240 seconds of sampled mic audio for Silero VAD v6.3 pause/level tracking and Gemini 3.1 Flash-Lite coaching (model override via `GEMINI_DELIVERY_MODEL`), measuring audible steadiness, fillers, restarts, and pace without storing raw WAV recordings.
- **Installation:** Install the backend lockfile and run `python -m scripts.install_silero` from `backend/` at deployment. The installer verifies the [Silero VAD v6.3](https://github.com/snakers4/silero-vad/tree/v6.3) ONNX model before use, falling back to energy-based pause measurements if unavailable.
- **Continuous Timeline & Baselines:** Pauses are counted inside mic turns, phrase endings are measured before internal gaps, and whole-call scores are computed independently of the three display intervals. Fewer than 3 seconds of speech or >2% near-full-scale clipping suppress grading. Personal baselines compare medians across up to 10 prior eligible same-language v2 calls (starting at 3 prior calls). Perceived tone is descriptive only and excluded from pricing, scoring, and buyer decisions.
- **Tension & Disagreement Guard:** Buyer tension reflects in-conversation actions (ignored questions, abrupt interruptions) and can ease after direct answers. If nearly copied tone cues conflict with measured pitch ranges, the same Gemini provider may perform one retry within the original timeout before falling back to local observations.

---

## Architecture

```mermaid
flowchart LR
    Mic["Trainee Mic (Tap / Hold / Auto / WS)<br/>10 Indian Langs + Hinglish & English"] -->|"audio + keyterms"| STT["Sarvam Saaras v4 STT<br/>ffmpeg 16kHz WAV + codemix"]
    STT -->|"transcript"| Gate["Cognitive Buyer Engine (<1ms)<br/>+ Sync Gates, Conviction & Mood"]
    Gate -->|"sanitized prompt +<br/>x-session-affinity"| LLM["Sarvam 105B Conversations<br/>SSE & Full-Duplex WS Streaming"]
    LLM -->|"sentence chunks"| TTS["Sarvam Bulbul TTS<br/>(Latest TTS / v4-flash / v3)<br/>FIFO Pipelining + Prosody"]
    TTS -->|"audio chunks"| UI["Live Call Stage + Coach Whisper<br/>+ Web Voice Coach"]
    Mic -.->|"consented 240s sample"| Delivery["Vocal Delivery (continuity-v2)<br/>Silero VAD v6.3 + Gemini 3.1 Flash-Lite"]
    Gate -->|"end of call"| Debrief["4-Part Debrief + 5-Skill Matrix<br/>+ Behind the Curtain Diff"]
    Delivery -->|"coaching cues"| Debrief
    Debrief -->|"points, quests & streaks"| Rewards["Gaming & Retention v2<br/>/#rewards + Org Leaderboard"]
    Debrief -->|"privacy-safe KPIs"| Team["Supervisor Dashboard<br/>/team + Drill Assignment"]
    Debrief -->|"cached translate"| Mayura["Sarvam Mayura v1<br/>POST /translate"]
    Debrief -->|"voice CRM note"| Dictate["Sarvam Dictate<br/>POST /v2/dictate"]
    Debrief -->|"voice_agent_handoff"| Samvaad["Sarvam Voice Agents (Samvaad)<br/>Webhook Tools & Coach Briefing"]
    Samvaad -->|"warm-up briefing"| Studio["Studio Skill Mastery"]
    ContentStudio["Sarvam Content Studio<br/>Instant Voice Cloning"] -->|"custom_voice_id"| TTS
    Cowork["Sarvam Cowork (Auth MCP)<br/>cowork.rezyona.cv/mcp"] -->|"mastery / debrief / recap / drill"| Studio
    Cowork -->|"Hey Cowork vault docs"| Gate
    Doc["PDF Brochure / Pricing Sheet"] -->|"parse job"| DocAI["Sarvam Document AI<br/>doc-ai/v1"]
    DocAI -->|"verified facts"| Gate
    Gate -.->|"async eval + safety"| Prism["Sarvam Prism<br/>POST /v2/systemone"]
```

---

## Installation & Setup Guide (Windows, macOS & Linux)

### Prerequisites
Install these four tools before cloning:
- **Python `3.12+`**
- **Node.js `20+`** (includes `npm`)
- **`ffmpeg`** (used to normalize browser microphone recordings to 16 kHz mono WAV for Sarvam Saaras v4 STT)
- **Git**

Install prerequisites in one line for your OS:

**Windows (PowerShell):**
```powershell
winget install Python.Python.3.12 OpenJS.NodeJS.LTS Gyan.FFmpeg Git.Git
```
*(Restart your terminal afterwards so `python`, `node`, and `ffmpeg` are on `PATH`.)*

**macOS (Homebrew):**
```bash
brew install python@3.12 node@20 ffmpeg git
```

**Ubuntu / Debian Linux:**
```bash
sudo apt update && sudo apt install -y python3 python3-venv python3-pip nodejs npm ffmpeg git
```

---

### Step 1: Clone the Repository & Configure Environment (`.env`)

**Windows (PowerShell):**
```powershell
git clone https://github.com/NitinNair123/Maketos.git
cd Maketos
Copy-Item .env.example .env
```

**macOS / Linux (bash / zsh):**
```bash
git clone https://github.com/NitinNair123/Maketos.git
cd Maketos
cp .env.example .env
```

Key environment variables in `.env`:

| Variable | Required? | Purpose |
| :--- | :---: | :--- |
| `SARVAM_API_KEY` | Recommended | Authenticates model APIs. Hosted Voice Agents and remote Cowork require separate setup. Supported integrations include (`sarvam-105b-conversations`, Token Factory `glm5.3-flash`, `sarvam-prism`, `saaras:v4`, `bulbul:v4-flash`, `mayura:v1`, `doc-ai/v1`, `dictate-v1`, Voice Agents, Content Studio & Cowork MCP) |
| SARVAM_VOICE_AGENT_ID | Optional | Deployed app ID. For admin outbound calls also set SARVAM_VOICE_AGENT_VERSION, SARVAM_VOICE_AGENT_TOKEN (Voice Agents bearer key), SARVAM_VOICE_AGENT_ORG_ID, SARVAM_VOICE_AGENT_WORKSPACE_ID, SARVAM_VOICE_AGENT_CONNECTION_ID and SARVAM_VOICE_AGENT_PHONE. Only call consenting recipients. |
| SARVAM_COWORK_MCP_SECRET | Optional | Set a private bearer token and register the HTTPS /api/cowork/mcp URL in Cowork. Local signed-in tools work independently. |
| `SARVAM_VOICE_AGENT_WEBHOOK_SECRET` | Optional | HMAC-SHA256 secret used to verify `X-Sarvam-Signature` on `POST /api/voice-agents/webhook` |
| `GEMINI_API_KEY` / `GROQ_API_KEY` | Optional | Fallback LLM providers if Sarvam LLM is unavailable |
| `ELEVENLABS_API_KEY` | Optional | Optional alternative TTS voice provider |
| `ENVIRONMENT` | Prod only | Runtime mode (`development` or `production`). Setting `ENVIRONMENT=production` enforces `Secure` cookies, HSTS, strict CORS/CSRF, and startup secret validation |
| `AUTH_SECRET_KEY` | Prod only | Secret key (`>= 32` characters) for signing `HttpOnly` session cookies (required when `ENVIRONMENT=production`; auto-generated in dev if unset) |
| `NEXT_PUBLIC_API_URL` | Optional | Backend API origin for the frontend (defaults to `http://localhost:8000` in dev; set to `""` when served behind a single-origin reverse proxy) |

> **Zero-API-Key Mode:** PitchCraft still boots and runs end-to-end with **Browser 0-credit Voice** and deterministic local fallbacks even if no API keys are configured.

---

### Step 2: Backend Setup & Launch (Terminal 1 — Port `8000`)

The SQLite database, **3 built-in playbooks** (*RankBoost Live*, *FlowSync Ops CRM*, *ShieldPay Smart POS*), and seeded login accounts are created automatically on first startup.

**Windows (PowerShell):**
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\pip.exe install -r requirements.lock   # or requirements.txt for flexible minimums
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000
```

**macOS / Linux (bash / zsh):**
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

---

### Step 3: Frontend Setup & Launch (Terminal 2 — Port `3000`)

Works identically on Windows, macOS, and Linux:
```bash
cd frontend
npm install
npm run dev
```

*(For a production build instead of dev mode, run `npm run build && npm run start`.)*

---

### Step 4: Verify Local Installation
1. Check backend readiness in your browser or terminal:
   - `http://127.0.0.1:8000/health/ready` → should return `{"status":"ok","service":"PitchCraft — AI Voice Sales Simulator","database":"ok"}`
2. Open **`http://localhost:3000/login`** in **Chrome or Edge** (recommended for Web Speech & Web Audio APIs).
3. Click **"Try Demo Account (1-Click Guest)"** to land on Studio.
4. Click **Voice Coach Briefing** in the Skill Mastery card to confirm the Samvaad coaching briefing works, then launch a practice call and end it to inspect the **Behind-the-Curtain Debrief**.

---

### Step 5: Production Deployment
For Linux server deployment with **systemd**, **Nginx**, **Cloudflare Tunnel**, TLS, and **automated daily SQLite backups** (`0 3 * * *` cron, 7-day rolling retention), see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

---

### Troubleshooting
- **Mic / STT errors:** Confirm `ffmpeg -version` runs in your terminal and that you opened `http://localhost:3000` (or `https://`) — browsers block microphone access on insecure non-localhost HTTP origins.
- **Port already in use (`8000` or `3000`):** Change the backend port via `--port 8001` (and set `NEXT_PUBLIC_API_URL=http://127.0.0.1:8001` in `frontend/.env.local`), or stop the existing process on that port.
- **CORS / cookie sign-in issues on custom domains:** Ensure `CORS_ORIGINS` and `ENVIRONMENT=production` match your HTTPS domain, and use `NEXT_PUBLIC_API_URL=""` when proxying `/api/*` through the same origin with Nginx.
- **Running without paid voice credits:** Select **Browser (0 API credits)** on Call Setup — `speechSynthesis` and Web Speech STT handle calls, drills, and Samvaad coach briefings completely free.

---

## Automated Verification & CI (0 Paid Voice Credits)

Every push and PR to `main` runs the GitHub Actions workflow in [.github/workflows/ci.yml](.github/workflows/ci.yml) using a fail-closed exact-commit checkout and pinned `backend/requirements.lock`.

| Check | Command | Last Verified Result (`v2.0.0`) |
| :--- | :--- | :--- |
| Backend test suite | `pytest -q` | `357 passed` (0 paid voice credits) |
| Adversary sweeps | `python scripts/run_adversary_suite.py --runs 5` | `20/20 passed` |
| Replay & divergence guardrails | `python scripts/run_replay_divergence.py` | `4/4 passed` |
| Frontend typecheck | `npm run typecheck` | `0` errors |
| Frontend Node tests | `node --test tests/*.mjs` | `20/20 passed` |
| Frontend production build | `NEXT_PUBLIC_API_URL="" npm run build` | `9/9` routes built cleanly |
| Deployment topology | `uvicorn app.main:app --workers 1` | Single-process required for default SQLite + in-memory locks/rate-limits/idempotency; migrate those stores to PostgreSQL + Redis before horizontal scaling |

> Historical milestone counts mentioned in the chronological changelog reflect the test count at the time each feature shipped.

**Windows (PowerShell):**
```powershell
# Full backend unit, auth/RBAC, security, streaming, cognitive buyer, rewards, supervisor, Document AI, RAG, Cowork vault, realism & Voice Agents suite (357 tests)
cd backend
.\.venv\Scripts\pytest.exe -v

# Automated Adversary Salesperson Bot (20/20 sweeps: secret-leak, discount suspicion, hang-up & unconvertible gates)
.\.venv\Scripts\python.exe scripts/run_adversary_suite.py --runs 5

# Empirical Replay & Divergence Benchmark (4/4 calibration guardrails)
.\.venv\Scripts\python.exe scripts/run_replay_divergence.py

# Frontend TypeScript check & Node tests
cd ..\frontend
npm run typecheck
node --test tests/*.mjs
```

**macOS / Linux (bash / zsh):**
```bash
cd backend
./.venv/bin/pytest -v
./.venv/bin/python scripts/run_adversary_suite.py --runs 5
./.venv/bin/python scripts/run_replay_divergence.py

cd ../frontend
npm run typecheck
node --test tests/*.mjs
```

---

## Security & Production Hardening
- **Two-Tier Auth & Admin Panel:** **Argon2id** password hashing (`argon2-cffi`, OWASP params, with seamless PBKDF2-to-Argon2id rehash on login), `HttpOnly; SameSite=Lax; Secure` HS256 JWT cookies, `token_version` revocation, Admin (`/admin`) vs. Limited quota isolation, and **100-credit Sarvam auto-lock** for guest accounts. See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).
- **Observability, Reliability & Scale:** SSE-safe **`ObservabilityMiddleware`** (`X-Request-ID`, `Server-Timing`, structured JSON access logs, and live rolling `p50`/`p95`/`p99` `latency_metrics` on `/api/system/status`), **`Idempotency-Key`** deduplication on `POST /api/sessions` (60s TTL), paginated `GET /api/sessions?limit=&offset=`, and automated daily SQLite backups (`sqlite3.Connection.backup()` with 7-day rolling retention).
- **API & Transport Hardening:** Strict CSRF `Origin`/`Referer` enforcement (including `/logout`), loopback-trusted proxy IP parsing, sliding-window rate limiters, bounded 64 KB chunked uploads, pure-ASGI security headers (`HSTS`, `DENY`, `nosniff`, `Referrer-Policy`), SQLite `PRAGMA foreign_keys=ON`, `/health/ready` DB readiness probe, and **Next.js `15.5.31`**.
- **DPDP Controls:** Explicit microphone consent gate + 1-click full session purge (`DELETE /api/sessions/{id}`, including `ProactiveEvent` cleanup).
- **Anti-Injection Hardening:** Deterministic Python achievements, XML-delimited untrusted speech/transcript tags, grounded quote verification, cross-chunk sanitization, and `409 Conflict` blocking debrief reads on active calls.

---

## Experimental & Optional Research

Optional CPU ONNX speech-student weights (`backend/models/speech-student-v1.onnx`, metadata and attributions in `backend/models/speech-student-v1.json`) and loader (`backend/app/engines/speech_student.py`) are bundled and unit-tested in the repository, but **disabled in production by default** via `ENABLE_SPEECH_STUDENT_MODEL=false`. The large-scale training notebooks (`backend/scripts/PitchCraft-v2-Hindi-Multitask.ipynb` and `backend/scripts/PitchCraft-v3-LargeScale-Hindi.ipynb` with `dataset_manifest_v3.json`) are experimental Colab pipelines and are **not** deployed in live inference.

Measured results from the Google Colab NVIDIA L4 pilot run (`PitchCraft-trained.zip`, CC BY 4.0 datasets, Meta XLS-R 300M Apache 2.0 distillation teacher only — no teacher weights distributed):

| Experiment | Dataset & Split | Key Measured Result | Deployment Status |
| --- | --- | --- | --- |
| **10-Language CPU Student** (`speech-student-v1.onnx`) | SUBESCO (actor-disjoint 14/2/4) + Google FLEURS (`hi_in`, `bn_in`, `ta_in`, `te_in`, `mr_in`, `gu_in`, `kn_in`, `ml_in`, `pa_in`, `or_in`) | Mid-phrase break (`gap`) AUC **0.9822–1.0000** (`hi_in`: 0.9989, 100% paired win on 9/10 languages, 96.67% on `pa_in`); trailing phrase fade (`fade`) AUC **0.8511–0.9389** (`hi_in`: 0.9100, 100% paired win on all 10 languages); unseen-actor 7-class acted Bengali macro-F1 **0.4465** (43.39% balanced acc; XLS-R teacher **0.6413** / 65.71%) | **Feature-flagged off** (`ENABLE_SPEECH_STUDENT_MODEL=false` in prod) |
| **Human-Rated English Fluency & Prosody** (`delivery-v2`) | SpeechOcean762 (5,000 clips; corrected 125 train / 125 unseen test speakers, 0 overlap) | XLS-R + rhythm reduced fluency MAE **21.3%** (`0.787 -> 0.619`, across-speaker `r = 0.792`, within-speaker `r = 0.411` vs `0.379`) and prosody MAE **22.8%** (`0.825 -> 0.637`, across-speaker `r = 0.786`, within-speaker `r = 0.351` vs `0.336`) | Research benchmark only (Mandarin L1 read English; not Indian sales calls) |
| **Full Bengali Scaling** (`bengali.npz`) | SUBESCO 7,000 clips (actor-disjoint 14/2/4; 2-take vs 5-take training) | Full test (1,400 clips, 4 unseen actors) macro-F1 **0.622 -> 0.638** (balanced acc **64.8% -> 66.1%**; val F1 **0.756 -> 0.767**) | Research benchmark only (acted Bengali) |
| **Hindi Speaking Pace (WPM)** (`pace.pt` vs ridge) | Google FLEURS `hi_in` (2,047 train / 234 dev / 399 test, prompt-disjoint) | Simple energy-envelope ridge (**19.42 WPM** MAE, `r = 0.390`) beat a small unpretrained CNN (**21.29 WPM** MAE, `r = 0.120`) | **Not deployed** — live pace continues using Silero VAD + Saaras STT |

Attributions: SUBESCO (Sultana et al., [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)), Google FLEURS (Conneau et al., [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)), SpeechOcean762 (Zhang et al., [OpenSLR 101](https://www.openslr.org/101/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)), Meta XLS-R 300M ([Apache 2.0](https://www.apache.org/licenses/LICENSE-2.0)).

---

## Roadmap & License
- Full `v2.0.0` release notes: [CHANGELOG.md](CHANGELOG.md).
- Shipped & upcoming milestones (Auth, In-call RAG, Methodology Scorecard, Multi-Playbook Library, RAG Citation Audit, Dictate, Samvaad, Cognitive Buyer, Supervisor `/team`, Gaming & Retention v2): see [docs/ROADMAP.md](docs/ROADMAP.md).
- Licensed under the [MIT License](LICENSE).
