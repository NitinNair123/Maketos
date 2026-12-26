# Deploying SalesSim AI Securely

This checklist covers deploying SalesSim AI to a remote Linux/cloud server behind HTTPS.

## 1. Required Production Environment Variables

Copy `.env.example` to `.env` on your server (never commit `.env` to Git) and configure:

```env
ENVIRONMENT=production

# Generate a strong 64-character hex signing key:
#   python -c "import secrets; print(secrets.token_hex(32))"
AUTH_SECRET_KEY=<replace-with-64-char-random-hex>

# Enforce HTTPS-only cookies and disable /docs, /redoc, /openapi.json
COOKIE_SECURE=true
COOKIE_SAMESITE=lax
DISABLE_API_DOCS=true
ALLOW_PUBLIC_SIGNUP=false

# Set exact public origin(s) for CORS & CSRF Origin checks
FRONTEND_ORIGIN=https://your-domain.com
CORS_ORIGINS=

# Seeded accounts (minimum 12 characters each in production!)
ADMIN_USERNAME=admin
ADMIN_EMAIL=admin@your-domain.com
ADMIN_PASSWORD=<strong-unique-admin-password>

LIMITED_USERNAME=demo
LIMITED_EMAIL=demo@your-domain.com
LIMITED_PASSWORD=<strong-unique-limited-password>

# Daily quotas enforced server-side for Limited accounts
LIMITED_DAILY_SESSION_LIMIT=3
LIMITED_DAILY_TURN_LIMIT=20
LIMITED_DAILY_TTS_CHAR_LIMIT=3000
LIMITED_DAILY_TRANSLATE_LIMIT=2
LIMITED_MAX_CUSTOM_PRODUCTS=1
LIMITED_ALLOW_VOICE_API=true
LIMITED_ALLOW_ELEVENLABS=false
```

> **Startup Safety:** When `ENVIRONMENT=production`, FastAPI refuses to boot if `AUTH_SECRET_KEY` is shorter than 32 characters or if `ADMIN_PASSWORD` / `LIMITED_PASSWORD` is shorter than 12 characters.

## 2. Reverse Proxy (HTTPS Required)

Run both services bound to localhost only, never exposed directly to the public internet:

- Backend: `uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1`
- Frontend: `npm run build && npm run start -- --hostname 127.0.0.1 --port 3000`

> Keep `--workers 1` while SQLite, rate-limiting, idempotency entries, and per-session locks are process-local. Before scaling horizontally across multiple workers or replicas, migrate the database to PostgreSQL and move session locks, idempotency keys, and rate-limit buckets to Redis.

Example **Caddyfile** (automatic Let's Encrypt TLS):

```caddy
your-domain.com {
    reverse_proxy /api/* 127.0.0.1:8000
    reverse_proxy /health 127.0.0.1:8000
    reverse_proxy 127.0.0.1:3000
}
```

When serving both frontend and API under the same origin (`https://your-domain.com`), set `NEXT_PUBLIC_API_URL=https://your-domain.com` before running `npm run build`.

## 3. Built-In Security Protections

- **Authentication:** Pure-stdlib PBKDF2-HMAC-SHA256 (`600,000` iterations, random 16-byte salt) + HS256 JWT stored in `HttpOnly`, `SameSite=Lax`, `Secure` (in prod) cookies.
- **Session Revocation:** `token_version` checked on every request; disabling a user, resetting their password, or calling `/api/auth/logout` with `{"logout_all": true}` immediately revokes existing tokens.
- **Two Access Tiers:**
  - **Admin (`role=admin`, `access_tier=full`):** Unrestricted API access + `/admin` account management dashboard.
  - **Limited (`role=limited`, `access_tier=limited`):** Server-enforced daily caps on calls, turns, TTS characters (graceful downgrade to browser TTS), translations, and custom playbooks; cannot access `/api/admin/*` or ElevenLabs (unless enabled).
- **Brute-Force & Burst Rate Limiting:** Sliding-window limits on login (`8` failed attempts / 15 min per IP + identifier), session creation, turns, and onboarding endpoints.
- **IDOR & CSRF Defense:** Every session/product query scopes to `current_user.id` (unless admin); cookie-authenticated state-changing requests validate `Origin`/`Referer` against `ALLOWED_ORIGINS`.
- **Security Headers:** Pure ASGI middleware sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, and `Strict-Transport-Security` (in production) without buffering SSE streams.
- **Key Rotation:** Rotate any API keys (`SARVAM_API_KEY`, `GEMINI_API_KEY`, `GROQ_API_KEY`, `ELEVENLABS_API_KEY`) that were ever pasted into chats or shared logs before going live.
