# PitchCraft — Voice-First AI Sales & Negotiation Coach

> **Sarvam AI Year-End Hackathon · Resolution 04: "Learn a New Skill"**  
> Practice real-world sales, objection handling, and negotiation across **11 Indian languages** against autonomous AI buyers — with emotion-driven voices, two-way interrupts, live coaching hints, and native-language debriefs. *(Powered by the SalesSim AI engine.)*

---

## Live Demo & Guest Access

- **Live App:** https://pitchcraft.rezyona.cv *(also available at https://rezyona.cv)*
- **Guest Account (Limited, Quota-Protected):**
  - **Username:** `demo`
  - **Password:** `Demo-PIXKhckN14ullT3T`
  - **Enforced Daily Limits:** `3` calls/day · `20` turns/day · `3,000` TTS chars/day (auto-degrades to browser TTS) · `2` translations/day · `1` custom playbook max.
  - Password changes and `/admin` endpoints are disabled for the shared guest account. Full-API Admin credentials are kept private.

---

## Why This Exists

New sales reps, founders, counselors, and freelancers usually learn by burning real leads on live phone calls. **SalesSim AI** turns that into a safe, repeatable skill-building loop: pitch realistic Indian prospects who have hidden budgets, competitor bluffs, past bad experiences, personal memories, and real walk-away patience — then inspect *what they were actually thinking behind the curtain*.

---

## Powered by Sarvam AI

| Layer | Sarvam Model / API | How SalesSim Uses It |
| :--- | :--- | :--- |
| **Conversational Brain (LLM)** | `sarvam-105b-conversations` (`POST /v2/chat/completions`) | Primary real-time prospect dialogue with SSE token streaming, `x-session-affinity` prompt caching, and Groq/Gemini/offline fallback |
| **Speech-to-Text (STT)** | `saaras:v4` (`POST /speech-to-text`) | `mode="codemix"` / `"transcribe"` across 11 Indian languages with dynamic product & competitor `keyterms` |
| **Text-to-Speech (TTS)** | `bulbul:v4-flash` + optional **Sarvam's latest TTS model** (`bulbul:v3` fallback) | Pinned persona voices per customer with emotion-driven prosody (`pace`, `pitch`, `loudness`, `temperature`) |
| **Translation** | `mayura:v1` (`POST /translate`) | 1-click native-language translation of the post-call coaching debrief across 9 Indian languages |

> **Preview Access Note:** Optional support for **Sarvam's latest TTS model** is built in via a private environment variable (`SARVAM_TTS_BETA_MODEL` in your local `.env`), leaving it disabled by default in the public repository with seamless fallback to `bulbul:v4-flash` → `bulbul:v3`. Users can switch anytime between **Expressive** (*Sarvam's latest TTS model*) and **Fast** (`bulbul:v4-flash`, lower latency) right from Call Setup or mid-call, with parallel ordered audio chunking.

---

## Key Features

### 1. "Learn a New Skill" Tutor Layer
- **5-Skill Sales Mastery Matrix:** Tracks *Discovery & Listening*, *Value Framing*, *Objection & Misconception Handling*, *Price & Margin Defense*, and *Ethical Qualification & Closing* (`0–100`), plus practice streaks and level progression.
- **Recommended Next Drill:** Automatically selects the best archetype and difficulty to train your weakest skill with one click.
- **In-Call Coach Whisper:** Toggleable 1-line live learning cue (`Coach: ON/OFF`) that stays strictly qualitative — never leaking hidden customer secrets.
- **4-Part "Behind the Curtain" Debrief:** *What You Did Well*, *Mistakes & Missed Opportunities*, *What You Could Have Said Instead*, and the *Claim vs. Hidden Reality* diff table + turn-by-turn trajectory chart — translatable via **Sarvam Mayura**.

### 2. Realistic Autonomous Buyers (Deterministic World Model)
- **3-Price Reservation Logic:** Every buyer tracks `expected_price`, `comfortable_price`, `current_reservation_price`, and `hard_budget_cap` in Python — reacting instantaneously (`<5ms`) to discounts, spoken Hindi/English numbers (`"18k"`, `"pandrah hazaar"`, `"half price"`), and quality-buyer discount suspicion.
- **Sanitized Disclosure Barrier:** Raw hidden budgets, competitor prices, and unconvertible reasons **never** enter the speaking LLM's prompt.
- **12-State Mood Gradient & Emotion-Driven Voice:** Smoothly shifts across `done_hanging_up` → `frustrated_ready_to_end` → `irritated_and_impatient` → `mildly_annoyed` → `suspicious_and_defensive` → `skeptical_and_probing` → `guarded_but_listening` → `curious_and_warming_up` → `interested_but_careful` → `impressed_and_leaning_in` → `convinced_and_engaged`, driving both dialogue cadence and Sarvam Bulbul voice prosody.
- **Context-Aware Two-Way Interrupts:**
  - *Trainee → Customer:* Mid-stream & mid-playback barge-in (`Tap to Interrupt` / `Hold to Interrupt` / text). Interruptions are graded as **`polite`**, **`neutral`**, or **`abrupt`** — polite clarifications never unfairly tank the customer's mood.
  - *Customer → Trainee:* Patient-scaled monologue detection lets impatient buyers cut in if you ramble, strictly mutually exclusive with trainee interrupts so the two never collide.
- **Persona Self-Memory, Cross-Call Follow-Ups & Retry Branching:** Buyers keep a consistent personal dossier across turns, remember prior calls on **Day +3 Follow-Up**, and let you **Retry from any turn** in an isolated branch without mutating history.

### 3. 11 Indian Languages End-to-End
`Hinglish` · `English (India)` · `Hindi` · `Tamil` · `Telugu` · `Kannada` · `Bengali` · `Marathi` · `Gujarati` · `Malayalam` · `Punjabi` — with native greetings, code-mixed phone cadence, regional persona city affinity, and pinned Sarvam voices.

---

## Architecture

```mermaid
flowchart LR
    Mic["Trainee Mic (Tap / Hold / Auto)<br/>11 Indian Languages + Hinglish"] -->|"audio + keyterms"| STT["Sarvam Saaras v4 STT<br/>mode=codemix / transcribe"]
    STT -->|"transcript"| Gate["Sync Offer Parser & Gates (<5ms)<br/>+ Mood Gradient & Interrupt Grader"]
    Gate -->|"sanitized prompt +<br/>x-session-affinity"| LLM["Sarvam 105B Conversations<br/>SSE Streaming"]
    LLM -->|"sentence chunks"| TTS["Sarvam Bulbul TTS<br/>(Latest TTS / v4-flash / v3)<br/>Emotion Prosody"]
    TTS -->|"FIFO audio chunks"| UI["Live Call Stage + Coach Whisper<br/>+ Two-Way Barge-In"]
    Gate -->|"end of call"| Debrief["4-Part Debrief + 5-Skill Matrix<br/>+ Behind the Curtain Diff"]
    Debrief -->|"1-click translate"| Mayura["Sarvam Mayura v1<br/>POST /translate"]
```

---

## Quick Start

### 1. Configure Environment
Copy `.env.example` to `.env` at the repo root and add your keys:
```powershell
Copy-Item .env.example .env
```
- `SARVAM_API_KEY` — Enables `sarvam-105b-conversations`, `saaras:v4`, `bulbul:v4-flash`, and `mayura:v1`.
- Optional: `GEMINI_API_KEY` / `GROQ_API_KEY` (LLM fallback), `ELEVENLABS_API_KEY` (optional voice fallback).
- *(Works out of the box with 0-credit Browser Voice & deterministic fallback even without API keys.)*

### 2. Start Backend (Terminal 1 — Port 8000)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000
```

### 3. Start Frontend (Terminal 2 — Port 3000)
```powershell
cd frontend
npm install
npm run dev
```
Open **http://localhost:3000** in Chrome or Edge.

---

## Automated Verification (0 Paid Voice Credits)

```powershell
# Full backend unit, auth/RBAC, security, streaming, memory & Sarvam stack suite (44 tests)
cd backend
.\.venv\Scripts\pytest.exe -v

# Automated Adversary Salesperson Bot (secret-leak, discount suspicion, hang-up & unconvertible gates)
.\.venv\Scripts\python.exe scripts/run_adversary_suite.py --runs 5

# Frontend TypeScript check
cd ..\frontend
npm run typecheck
```

---

## Security & Privacy
- **Two-Tier Auth & Hardening:** PBKDF2-HMAC-SHA256 password hashing (`600,000` iterations), `HttpOnly; SameSite=Lax; Secure` HS256 JWT cookies, `token_version` revocation, CSRF `Origin` checks, sliding-window brute-force & burst rate limiters, pure-ASGI security headers (`HSTS`, `DENY`, `nosniff`), and Admin vs. Limited quota isolation. See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).
- **DPDP Controls:** Explicit microphone consent gate + 1-click full session purge (`DELETE /api/sessions/{id}`).
- **Anti-Injection Hardening:** Deterministic Python achievements, XML-delimited untrusted speech/transcript tags, grounded quote verification, and `409 Conflict` blocking debrief reads on active calls.
- **Credit Safety Caps:** Built-in character and daily turn ledger (`CreditUsageLedger`) with configurable limits in `.env`.

---

## Roadmap & License
- Upcoming milestones (Multi-user auth, In-call RAG document sharing, UI refresh): see [docs/ROADMAP.md](docs/ROADMAP.md).
- Licensed under the [MIT License](LICENSE).
