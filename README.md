# SalesSim AI — Voice-First AI Customer Sales Simulator

Practice English & Hinglish sales conversations against autonomous AI customers governed by a deterministic internal world model (3-price reservation logic, 4-layer strategic deception, sanitized disclosure barrier, pinned voices, and walk-away patience).

## Quick Start (Windows PowerShell)

### 1. Configure API Keys (Optional for 0-Credit Testing, Required for Live Cloud Voices/LLMs)
Copy `.env.example` to `.env` in this root folder and paste your free-tier keys:
- `SARVAM_API_KEY` — Native Hinglish STT (`saarika:v2`) & TTS (`bulbul:v2`)
- `ELEVENLABS_API_KEY` — Expressive Low-Latency TTS (`eleven_flash_v2_5` at 0.5x credit cost)
- `GROQ_API_KEY` and/or `GEMINI_API_KEY` — Free-tier fast conversational LLM & Whisper STT

*(Even before adding keys, the app boots and runs end-to-end using Browser Indian Speech & deterministic local fallback rules!)*

### 2. Start Backend (Terminal 1 — Port 8000)
```powershell
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

### 3. Start Frontend (Terminal 2 — Port 3000)
```powershell
cd frontend
npm run dev
```
Open http://localhost:3000 in Chrome or Edge.

## Useful CLI Verification Tools (0 Voice Credits)

- **Automated Adversary Salesperson Bot (Tests secret-leak barrier, discount suspicion & autonomous hang-up):**
  ```powershell
  cd backend
  .\.venv\Scripts\python.exe scripts/run_adversary_suite.py --runs 5
  ```
- **Week-1 Hinglish Voice Ear Test (Compare Sarvam Bulbul vs ElevenLabs Flash v2.5 side-by-side):**
  ```powershell
  cd backend
  .\.venv\Scripts\python.exe scripts/compare_voices_ear_test.py --limit 3
  ```
