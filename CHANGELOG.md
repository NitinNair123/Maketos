# Changelog

All notable changes to **PitchCraft (powered by SalesSim AI)** are documented in this file.

## [2.0.0] - 2026-12-29

Final production release bundling all verified AI, voice, coaching, supervisor, gamification, security, and observability features live at `https://pitchcraft.rezyona.cv`.

### Production-Live Features

#### Core AI & Voice Architecture
- **11 Active Sarvam AI Products:** Sarvam 105B Conversations, Token Factory (`glm5.3-flash`), Sarvam Prism System-1 (`POST /v2/systemone`), Saaras v4 STT, Sarvam Dictate (`POST /v2/dictate`), Bulbul TTS (`audio/mpeg` + LRU cache), Mayura v1 Translate, Document AI (`doc-ai/v1`), Voice Agents (Samvaad), Content Studio (voice cloning), and authenticated Cowork Remote MCP.
- **12 Voice Modes:** Full end-to-end support for **10 official Indian languages** (Hindi, Tamil, Telugu, Kannada, Bengali, Marathi, Gujarati, Malayalam, Punjabi, Odia) plus **Hinglish** and **English (India)**.
- **Full-Duplex WebSocket Voice Streaming:** Bidirectional low-latency voice endpoint (`/api/sessions/{id}/voice`) alongside SSE streaming with gapless pre-decoded audio playback and two-way barge-in.
- **Web Voice Coach:** Standalone voice coaching experience served at `/voice-coach.html`.
- **Cold-Call Telephony Realism:** Unknown-number pickups, randomized mid-day interruption scenarios, strict Turn `< 2` disclosure barrier, Indian dual-tone ringback, optional comfort noise, Phone View mobile dialer toggle, and 10s dead-air silence check-ins.

#### Computational Cognitive Buyer Engine
- **`backend/app/engines/cognitive_buyer.py`:** Replaces purely rule-based reactions with structured `BeliefDimension` and `CognitiveBuyerState` tracking — combining Bayesian belief updates, Prospect-Theory concession modeling, patience/trust gradients, and deterministic close-gate verification.
- **Empirical Calibration (`v2.0.0`):** Grounded against 4 open sales and negotiation datasets (`AIxBlock 92k`, `CaSiNo`, `CraigslistBargains`, `Sales Transcripts`).
- **In-Call RAG Document Verification:** Live PDF/TXT document sharing with `<2ms` chunk retrieval and real-time `Doc Verified` / `Doc Mismatch` checks against spoken trainee claims.

#### Vocal Delivery Coaching (`continuity-v2`)
- **240s Delivery Analysis:** Silero VAD v6.3 + Gemini 3.1 Flash-Lite vocal delivery coaching capturing pacing, pauses, filler patterns, and fluency insights.
- **Behind-the-Curtain Debrief & Follow-Up:** Deterministic 6-stage methodology scorecard (`SPIN`, Value, `LAER`, `MEDDIC`, `BATNA`, Ethical Closing), Claim vs. Hidden Reality diff, red-pen transcript markup, **Deal Calc** drawer, dictated CRM notes, spoken Samvaad coach briefings, WhatsApp/Email recap drafts, and 1-click Mayura translation.

#### Supervisor / Senior Coaching Tab (`/team`)
- **Batched Roster Analytics:** `roster_summary` comparison table with team and per-trainee KPIs.
- **Filtering & Flags:** Call Type, Outcome, and Language filters plus recurring coaching flags panel.
- **Manager Workflows:** **Copy 1-on-1 Brief**, **Export CSV**, **Assign Next Practice Drill** (`PUT /api/team/drill/{trainee_id}`, `POST /api/team/drill/complete`), quick coaching templates, and note status filters with deletion (`DELETE /api/team/notes/{note_id}`).
- **Privacy Guardrail:** Exposes coaching metrics and summaries only — zero raw call transcripts or audio exposed.

#### Behavioral Gaming & Retention Engine v2 (`/#rewards`)
- **6 Named Ranked Tiers:** Progression from `Bronze Caller` to `Master Closer`.
- **Daily Practice Streaks:** Streak multipliers (`1.10×` → `1.50×`) plus auto-consumed **Streak Freeze Shields** (`80` pts).
- **Daily Quests & Boosts:** 3 always-visible daily quests (`POST /api/rewards/quests/{id}/claim`) and High-Stakes `2×` Boost (`120` pts, `POST /api/rewards/boost/arm`).
- **Cosmetics & Competition:** 6 unlockable player cards (`ocean`, `mint`, `sunset`, `cosmos`, `apex`, `titan`) and privacy-safe same-org Weekly/Lifetime leaderboard (`GET /api/rewards/leaderboard`).
- **Anti-Farming Guard:** Single-turn calls (`distinct_turns < 2`) receive 10% points with no streak, quest, bonus, or boost credit.

#### Hands-Free "Hey Cowork" Vault & Dedicated MCP Ingress
- **Shared Collateral Vault:** `backend/shared_docs/` grounded collateral docs searchable via `"Hey Cowork"` voice command (`GET /api/cowork/vault/docs`, `POST /api/cowork/sessions/{id}/voice-command`), automatically injecting shared docs into in-call RAG and notifying the active AI buyer.
- **Private Cowork Action Copilot & MCP:** Authenticated Remote MCP JSON-RPC 2.0 server at `https://cowork.rezyona.cv/mcp` (`get_skill_mastery`, `get_latest_debrief`, `get_followup_recap`, `recommend_next_drill`) plus in-call/debrief Email, WhatsApp, and `.ics` packet drafting.

#### Security, Observability & Reliability
- **Hardened Auth:** Argon2id password hashing (OWASP params) with seamless PBKDF2-to-Argon2id upgrade on login and enforced daily guest quotas with 100-credit Sarvam auto-lock safety cap.
- **Observability:** SSE-safe `ObservabilityMiddleware` (`X-Request-ID`, `Server-Timing`, structured JSON logs, rolling `p50`/`p95`/`p99` latency metrics on `/api/system/status`).
- **Storage & Middleware:** SQLite WAL mode (`synchronous=NORMAL`, `busy_timeout=15000`), `SafeGZipMiddleware`, `RequestBodySizeLimitMiddleware` (`413 Payload Too Large`), `Idempotency-Key` session deduplication, paginated `GET /api/sessions`, global JSON error envelopes, and `0` backend circular imports.
- **Automated Backups & CI:** Daily SQLite backups with 7-day retention and full GitHub Actions CI across backend pytest, adversary sweeps, replay divergence, TypeScript typecheck, Node tests, and Next.js production build.

### Experimental / Feature-Flagged (Off by Default)
- **CPU ONNX Speech Student (`speech-student-v1.onnx`):** Bundled and unit-tested in `backend/models/` but **disabled in production** via `ENABLE_SPEECH_STUDENT_MODEL=false` pending larger-scale validated weights.
- **Large-Scale Training Pipelines:** `backend/scripts/PitchCraft-v2-Hindi-Multitask.ipynb` and `backend/scripts/PitchCraft-v3-LargeScale-Hindi.ipynb` (`dataset_manifest_v3.json`) are included as experimental research notebooks and are **not** deployed in live inference.

### Verification Summary
- Backend test suite: `357` passed (`pytest -q`, including private confidentiality guards)
- Adversary sweeps: `20/20` passed (`scripts/run_adversary_suite.py --runs 5`)
- Replay divergence guardrails: `4/4` passed (`scripts/run_replay_divergence.py`)
- Frontend TypeScript: `0` errors (`npm run typecheck`)
- Frontend Node tests: `20/20` passed (`node --test tests/*.mjs`)
- Frontend production build: `9/9` pages (`NEXT_PUBLIC_API_URL="" npm run build`)
