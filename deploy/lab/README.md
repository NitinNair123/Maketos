# PitchCraft 3.0 lab

Only deploy the development/v3 branch here. The preview host is https://lab.rezyona.cv.
The existing Cloudflare connector maps just this hostname to 127.0.0.1:8322.
The lab proxy is an independent unprivileged Nginx process. No system Nginx reload is needed.

| Unit | Loopback port | Working directory below /srv/pitchcraft-lab |
| --- | --- | --- |
| pitchcraft-lab-proxy | 8322 | deploy/lab |
| pitchcraft-lab-api | 8320 | backend |
| pitchcraft-lab-web | 3320 | frontend |

The pitchcraft-lab account owns this checkout and its Python venv. Use the locked
backend dependencies and npm ci. Build with NEXT_PUBLIC_API_URL=https://lab.rezyona.cv
and NEXT_TELEMETRY_DISABLED=1. Run builds with systemd-run in pitchcraftlab.slice.
Keep the build and active web release in separate directories during upgrades.

The API alone receives /etc/pitchcraft-lab.env (root, mode 0600). Use independent
random values for AUTH_SECRET_KEY, ADMIN_PASSWORD and LIMITED_PASSWORD. Never copy
the demonstration environment, user records, audio or provider keys into this lab.
Use fictional data. External inference is unconfigured until a provider is selected.

```dotenv
ENVIRONMENT=production
APP_NAME="PitchCraft 3.0 Lab"
DATABASE_URL=sqlite+aiosqlite:////srv/pitchcraft-lab/data/lab.db
FRONTEND_ORIGIN=https://lab.rezyona.cv
COOKIE_NAME=__Host-pitchcraft_lab
COOKIE_SECURE=true
ALLOW_GUEST_DEMO=false
ALLOW_PUBLIC_SIGNUP=false
DISABLE_API_DOCS=true
ADMIN_USERNAME=admin
ADMIN_EMAIL=admin@lab.rezyona.cv
LIMITED_EMAIL=demo@lab.rezyona.cv
DEFAULT_PROVIDER_MODE=gemini_live_webrtc
DEFAULT_VOICE_STRATEGY=silent_dev
```

Set the lab Gemini and Sarvam credentials in the protected API environment.
New practice starts on Gemini Live 1. Users can disable automatic backup before connecting.
A provider failure switches the existing call to Gemini + Sarvam after draining the
transcript. Mic access failures and account limits stay on the selected route.

On Hindi and Hinglish backup calls the server can draft one text reply while
the caller speaks. The preview is private to the voice socket and can survive
a pause within the same utterance. Only a verified final transcript can release
it. The final determines the actual turn, price, emotional state, safety checks
and callback. A changed request may cost another text generation. No speculative
audio is sent to the speech provider.

Early drafts prefer Gemini. When the first opportunity to draft arrives at
the speech endpoint, the Hindi and Hinglish backup tries Sarvam text first
for in-progress buyers without purchase permission. Either model can fall
back to the other before the first token. If Gemini stalls, Sarvam takes over. For 45 seconds the same call prefers Sarvam on
time-sensitive turns. Earlier forecasts can try Gemini again during this window.
Check the stream's done event for actual_providers.brain and anticipated.
Measure latency from the end of the microphone input to audible browser playback.
Server generation timings alone exclude recognition, network and playback delays.

Keep data, backend/shared_docs and frontend/.next/cache writable by the lab user.
Install the service, target and slice files in /etc/systemd/system and enable
pitchcraft-lab.target. The resource budget is shared by the lab units.
Check /health/ready and verify anonymous demo login returns 403.
For rollback, stop pitchcraft-lab.target and remove only the lab hostname route.
Keep the database and its SQLite WAL files together. The demo services run independently.
