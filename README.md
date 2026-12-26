# Krikbuzz Live

Full-stack, real-time cricket match centre featuring live scorecards, ball-by-ball commentary, over predictions, fan leaderboard, moderated realtime chat, and grounded Gemini AI insights.

- **Live Frontend URL:** https://krick-buzz-eosin.vercel.app/
- **Live Backend URL:** https://krikbuzz-api-c24a.onrender.com (WebSocket: `wss://krikbuzz-api-c24a.onrender.com/ws?matchId=demo&since=0`)
- **Repository:** https://github.com/singhparmeet12/KrickBuzz (`master`)

## Architecture & Authoritative Stack

- **Frontend:** Next.js 15 (App Router), React 19, TypeScript, Tailwind CSS v4, Framer Motion, Lucide React
- **Backend:** Python 3.13, Django 5.2, Django REST Framework, Django Channels 4.3, Daphne 4.2 ASGI
- **Database:** PostgreSQL (Neon PostgreSQL in production), Django ORM
- **Realtime:** Native WebSocket (`/ws?matchId=<id>&since=<seq>`) + Redis (`channels_redis`)
- **Auth:** Custom Django `User` model, Simple JWT (Bearer HS256), `BCryptSHA256PasswordHasher`, RBAC (`FAN` / `ADMIN`), Next.js `HttpOnly; SameSite=Lax` cookie BFF routes
- **Background Workers:** Independent `run_demo_simulator` (Redis leader lock) and `run_commentary_worker` (durable PostgreSQL `AICommentary` queue)
- **AI:** Google Gemini API (`google-genai` Python SDK) — backend-only secret

> Backend is strictly Python/Django/PostgreSQL/Redis (no Node.js, Express, Prisma, or Socket.IO on the backend). See [ARCHITECTURE.md](ARCHITECTURE.md) for diagrams and protocols.

## Project Layout

```text
KrickBuzz/
├── backend/                # Django ASGI backend (Render web + 2 workers)
│   ├── build.sh            # Render build script
│   ├── config/             # settings.py, urls.py, asgi.py, wsgi.py
│   ├── apps/               # core, accounts, matches, predictions, chat, ai
│   ├── scripts/            # ws_load_test.py (50-client native WS load test)
│   ├── manage.py
│   └── requirements.txt
├── frontend/               # Next.js App Router frontend (Vercel)
│   ├── vercel.json
│   ├── src/app/            # /, /matches/[id], /login, /signup, BFF /api/*
│   ├── src/components/     # Broadcast UI components & match panels
│   ├── src/hooks/          # useMatchLive shared WS hook
│   └── src/lib/            # Typed API client, config, cricket helpers, cookie auth
├── render.yaml             # Render Blueprint (API + simulator + commentary worker)
├── docker-compose.yml      # Optional local PostgreSQL 16 + Redis 7
├── .env.example            # Complete placeholder-only env template
├── ARCHITECTURE.md
└── README.md
```

## API & WebSocket Summary

| Method / Protocol & Route | Auth | Summary |
|---|---|---|
| `GET /api/health` | Public | Returns `{"status": "ok"}` |
| `POST /api/auth/signup` | Public | Always creates `FAN` account; returns `{token, user}` |
| `POST /api/auth/login` | Public | Returns `{token, user}` (`401` generic failure) |
| `GET /api/auth/me` | Bearer JWT | Current user profile |
| `GET /api/matches` | Public | Lists DB matches (`demo` first, `[]` if empty) |
| `GET /api/matches/:id/balls?since=<seq>` | Public | Persisted deliveries `seq > since` ascending + commentary |
| `POST /api/matches/:id/simulate` | Admin JWT | Manual single-ball delivery (`401`/`403`/`409`) |
| `POST /api/matches/:id/predictions` | Auth JWT | Submit `0-5`, `6-10`, `11+` (Match-locked, `409` if locked/dup) |
| `GET /api/matches/:id/leaderboard` | Public | Persisted `SCORED` prediction rankings |
| `GET /api/matches/:id/chat?limit=50` | Public | Bounded accepted chat history (max `100`) |
| `POST /api/matches/:id/chat` | Auth JWT | Atomic Redis Lua rate limit (`5/10s` -> `429`) + Gemini moderation (`422`/`503`) |
| `POST /api/matches/:id/ask` | Public | DB-grounded Gemini Q&A (`503` fail-closed) |
| `WS /ws?matchId=<id>&since=<seq>` | Public | Read-only live feed: `ball`, `commentary`, `leaderboard`, `chat`, `error` |

## Local Development Setup

```powershell
# Backend
Copy-Item .env.example backend\.env
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
cd backend
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py seed_demo_match
.\.venv\Scripts\daphne.exe -b 127.0.0.1 -p 8000 config.asgi:application

# Optional local Postgres & Redis (Docker)
docker compose up -d

# Continuous Demo Simulator (separate terminal)
cd backend
.\.venv\Scripts\python.exe manage.py run_demo_simulator --match-id demo --interval 2.5

# Async Commentary Worker (separate terminal)
cd backend
.\.venv\Scripts\python.exe manage.py run_commentary_worker

# Frontend (separate terminal)
cd frontend
Copy-Item .env.example .env.local
npm ci
npm run dev
```

- Frontend: `http://localhost:3000` (Live match centre: `http://localhost:3000/matches/demo`)
- Backend HTTP/WS: `http://localhost:8000` (`ws://localhost:8000/ws?matchId=demo&since=0`)

## Secure Admin Bootstrap

No public admin signup route exists. Run inside the backend environment with `ADMIN_BOOTSTRAP_SECRET` (`>= 16` chars):

```powershell
$env:ADMIN_BOOTSTRAP_SECRET = "replace-with-strong-random-secret"
$env:ADMIN_BOOTSTRAP_SECRET_CONFIRM = $env:ADMIN_BOOTSTRAP_SECRET
$env:BOOTSTRAP_ADMIN_EMAIL = "admin@yourdomain.com"
$env:BOOTSTRAP_ADMIN_NAME = "Match Admin"
$env:BOOTSTRAP_ADMIN_PASSWORD = "Use-A-Strong-Unique-Password!"
.\.venv\Scripts\python.exe manage.py bootstrap_admin
```

## Production Deployment (Render + Vercel + Neon + Redis)

1. **Neon PostgreSQL:** Create a database and copy its SSL connection URL (`?sslmode=require`). Use the **direct** URL for migrations and row locking (`SELECT ... FOR UPDATE`), or set `DB_CONN_MAX_AGE=0` when using Neon's `-pooler` endpoint.
2. **Managed Redis:** Provision Redis supporting Lua scripts (`EVAL`) and TLS (`rediss://...`), e.g., Render Key Value or Upstash Redis.
3. **Render Blueprint (`render.yaml`):** Connect this repository on Render and create the three services:
   - `krikbuzz-api` (Web Service: `daphne -b 0.0.0.0 -p $PORT config.asgi:application`, health check `/api/health`, pre-deploy `migrate && seed_demo_match`)
   - `krikbuzz-simulator` (Background Worker: `run_demo_simulator --match-id demo --interval 2.5 --loop`)
   - `krikbuzz-commentary-worker` (Background Worker: `run_commentary_worker --poll-seconds 1.0 --batch-size 10`)
   - Set `sync: false` secrets: `DJANGO_ALLOWED_HOSTS`, `DATABASE_URL`, `REDIS_URL`, `FRONTEND_URL`, `BACKEND_URL`, `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS`, `ADMIN_BOOTSTRAP_SECRET`, `GEMINI_API_KEY`.
   - Production (`DJANGO_DEBUG=false`) enforces unique `DJANGO_SECRET_KEY >= 32` chars, `JWT_SECRET >= 32` chars, `DATABASE_URL`, and `REDIS_URL` (no SQLite or `InMemoryChannelLayer` fallback).
4. **Vercel Frontend (`frontend/`):** Import the repo with **Root Directory = `frontend`** (uses `frontend/vercel.json`). Set:
   - `NEXT_PUBLIC_API_BASE_URL=https://<render-api-domain>`
   - `NEXT_PUBLIC_WS_BASE_URL=wss://<render-api-domain>`
   - `INTERNAL_API_BASE_URL=https://<render-api-domain>`
   - Never expose `GEMINI_API_KEY`, `JWT_SECRET`, `DATABASE_URL`, or `REDIS_URL` to Vercel `NEXT_PUBLIC_*` vars.

## Verification Commands

```powershell
# Backend checks & tests
cd backend
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test

# Production deploy check (with prod-like env vars)
$env:DJANGO_DEBUG="false"; $env:DJANGO_SECRET_KEY="x"*40; $env:JWT_SECRET="y"*40
$env:DATABASE_URL="postgresql://user:pass@host/db?sslmode=require"; $env:REDIS_URL="rediss://default:pass@host:6379/0"
.\.venv\Scripts\python.exe manage.py check --deploy

# Live Redis integration tests (once REDIS_URL available)
$env:TEST_REDIS_URL = "redis://localhost:6379/0"
.\.venv\Scripts\python.exe manage.py test apps.matches.tests_ws.RedisIntegrationWebSocketTests apps.chat.tests.RedisRateLimiterIntegrationTests

# 50-client native WebSocket load test
.\.venv\Scripts\python.exe scripts\ws_load_test.py --url wss://<render-api-domain>/ws --match-id demo --clients 50 --since 0 --duration 15

# Frontend checks & build
cd ..\frontend
npm run lint
npm run typecheck
npm run build
```

## Production Smoke-Test Checklist

- [ ] Homepage `/` loads with real featured match data from `GET /api/matches`
- [ ] Match list renders correctly (or intentional empty state when empty)
- [ ] `/matches/demo` loads persisted scoreboard and ball history
- [ ] Signup & login work via `HttpOnly` cookie BFF routes
- [ ] Auth survives page refresh (`/api/session/me`)
- [ ] Logout clears `krikbuzz_token` cookie cleanly
- [ ] Live ball feed updates via `wss://.../ws?matchId=demo`
- [ ] Scoreboard matches backend API (`totalRuns`, `totalWickets`, `oversDisplay`, `runRate`, `requiredRunRate`)
- [ ] Predictions submit, lock on first ball of over, and score idempotently (10/3/0)
- [ ] Chat moderation blocks abuse (`422`), rate limit enforces `5/10s` (`429` + `Retry-After`)
- [ ] Leaderboard updates live after completed overs without exposing private user data
- [ ] AI commentary arrives asynchronously (tagged **AI** or **Fallback**)
- [ ] Ask the Match returns grounded DB-backed answers (refuses unavailable stats; `503` on outage)
- [ ] WebSocket reconnect replays missed balls without gaps or duplicates
- [ ] `POST /api/matches/demo/simulate` rejects anonymous (`401`) and `FAN` (`403`) requests

## Verified vs. Unverified Production Capabilities

- **Verified live on deployed stack (Vercel + Render Free + Neon PostgreSQL + Upstash Redis):**
  - Frontend routes (`/`, `/matches/demo`, `/login`, `/signup`): all **HTTP 200**; CORS header verified for `https://krick-buzz-eosin.vercel.app`.
  - Backend health (`GET /api/health`): **HTTP 200 `{"status": "ok"}`**.
  - Auth & RBAC: signup ignores client `role: "ADMIN"` (forces `FAN`, **201**), duplicate email **400**, wrong password **401**, login **200**, `POST /api/matches/demo/simulate` anon **401** / `FAN` **403**.
  - Continuous simulator (`--loop --wait-for-lock`): runs independently across rolling deploys and loops matches while preserving strictly increasing `seq` (verified through `seq=548+`).
  - Predictions & leaderboard: anon **401**, invalid bucket **400**, locked over **409**, valid future over **201**, duplicate **409**, public leaderboard exposes zero private fields.
  - Upstash Redis live integration tests (`apps.chat.tests.RedisRateLimiterIntegrationTests`, `apps.matches.tests_ws.RedisIntegrationWebSocketTests`): **passed (`2.177s`)**.
  - Single live `wss://` client: connected (`3.15s`), replayed missed balls in order without gaps/duplicates, and received live `ball` + `commentary` events.
  - 50-client live `wss://` load test (`ws_load_test.py` after `6d9747b`):
    - Run 1 (`since=538`): **`50/50` connected, `0` failed, `200` messages, `0` gaps, `0` duplicates, `0` out-of-order**.
    - Run 2 (back-to-back pure-live `since=548` on Render Free): **`27/50` connected, `23` HTTP `502`**, `0` gaps/duplicates/out-of-order, `p50=2904.9ms` (cross-region Render US ↔ Neon SG ↔ Upstash Mumbai on 0.1 CPU Free tier).
  - Live Gemini AI features (Free Tier `gemini-3.5-flash-lite` on Render):
    - `POST /api/matches/demo/ask` (grounded score/run rate): **HTTP 200** (`4.31s`), exact match with persisted DB stats (`58/0`, `4.3 ov`, `RR 12.89`).
    - `POST /api/matches/demo/ask` (unavailable toss/humidity): **HTTP 200** (`5.03s`), explicit refusal (*"The available match data does not contain that information."*).
    - `POST /api/matches/demo/chat` (abusive message): **HTTP 422** (`category: "threat"`).
    - `POST /api/matches/demo/chat` (6 **concurrent** clean requests in 10s via Upstash Redis Lua): **`5× HTTP 201, 1× HTTP 429` (`Retry-After: 10`)**.
    - Live Gemini AI commentary: confirmed generating real AI output (`seq=384`, `status="GENERATED"`, `source="ai"`); `COMMENTARY_MIN_INTERVAL_SECONDS=300` keeps background usage within the 500 req/day Free Tier limit (with 429 daily-quota backoff and `AQ.`/`AIza` redaction).
- **Verified locally:**
  - `manage.py check`: `0` issues; `makemigrations --check --dry-run`: `No changes detected`.
  - Backend automated tests: **`97 passed, 0 failed, 4 skipped`** (SQLite + `InMemoryChannelLayer` + mocked Gemini; `apps.ai` 14/14 re-verified after `6f769cc`).
  - Frontend `npm run lint`, `npm run typecheck`, `npm run build`: **all passed** (`11/11` routes).
  - Single-process Daphne 50-client WS replay load test (`InMemoryChannelLayer`): **`50/50` connected in `0.64s`, `0` failed, `0` gaps, `0` duplicates, `0` out-of-order**.
  - Security checks: BFF Origin/CSRF guard, `MATCH_ID_RE` proxy validation, `HttpOnly` JWT cookie (no `localStorage`), secret scan clean.
- **Pending / unverified:**
  - Dedicated PostgreSQL multi-writer concurrency tests (`USE_POSTGRES_FOR_TESTS=true`, 2 skipped tests).
  - Interactive browser/responsive audit (`1440px` / `1024px` / `390px`) via Playwright or Chrome DevTools.
  - Good-to-have **G2** (AI innings summary with 3 highlights) and Bonus features (push notifications, PWA offline, voice Ask) are not implemented.

## Known Limitations

- `npm audit` reports 2 transitive advisories (1 moderate, 1 high) in `postcss <= 8.5.22` bundled inside `next@15.5.31` (build-time CSS compiler only; not exposed to user input; safe fix requires major `next@16` upgrade).
- Commentary uses a durable PostgreSQL polling queue (`run_commentary_worker`); high-volume scale can swap the transport to Redis Streams or Celery without changing `process_commentary_job()`.
- Cricket rules simplify dismissals on run-outs (replaces striker) and omit free hits, overthrows, and retired hurt.

## Development Phases

- [x] **Phase 1:** Repository setup, Django ASGI architecture, models, migrations, `/api/health`
- [x] **Phase 2:** JWT auth API, database-backed RBAC, admin bootstrap, demo seed, `GET /api/matches`
- [x] **Phase 3:** Cricket scoring engine, atomic `seq`, scoreboard, simulator worker, balls & admin simulate APIs
- [x] **Phase 4:** Native Django Channels `/ws` fan-out, race-free replay, gap-fill, 50-client load script
- [x] **Phase 5:** Predictions, Match-locked over locking, idempotent scoring (10/3/0), leaderboard API & WS
- [x] **Phase 6:** Fan chat API, atomic Redis Lua rate limit (`5/10s`), fail-closed Gemini moderation (`422`/`503`), WS chat
- [x] **Phase 7:** Async PostgreSQL-queued Gemini commentary worker, WS `commentary`, grounded `POST /api/matches/:id/ask`
- [x] **Phase 8:** Premium dark mobile-first Next.js frontend with `HttpOnly` cookie BFF auth & shared WS hook
- [x] **Phase 9:** Security audit, BFF CSRF/Origin hardening, `npm audit`, 50-client Daphne WS replay load test
- [x] **Phase 10:** Production deployment configs (`render.yaml`, `build.sh`, `vercel.json`), strict prod guards & final docs
