# Krikbuzz Live

Full-stack, real-time cricket match centre featuring live scorecards, ball-by-ball commentary, over predictions, fan leaderboard, moderated realtime chat, and grounded Gemini AI insights.

## Stack (Authoritative — Section 2)

- **Backend:** Python 3.13, Django 5, Django REST Framework, Django Channels, Daphne ASGI
- **Database:** PostgreSQL (Neon PostgreSQL in production), Django ORM
- **Realtime:** Native WebSocket (`/ws?matchId=<id>&since=<seq>`) + Redis (`channels_redis`)
- **Auth:** Custom Django `User` model, Simple JWT (Bearer), `BCryptSHA256PasswordHasher`, RBAC (`FAN` / `ADMIN`)
- **AI:** Google Gemini API (`google-genai` Python SDK)
- **Frontend (Phase 8):** Next.js (App Router), React, TypeScript, Tailwind CSS, Framer Motion, Lucide

> Note: Backend uses strictly Python/Django/PostgreSQL/Redis (no Node.js, Express, Prisma, or Socket.IO on the backend).

## Project Layout

```text
KrickBuzz/
├── backend/                # Independently deployable Django ASGI backend
│   ├── config/             # settings.py, urls.py, asgi.py, wsgi.py
│   ├── apps/
│   │   ├── core/           # GET /api/health & foundation tests
│   │   ├── accounts/       # Custom User model & auth
│   │   ├── matches/        # Match, Ball, AICommentary
│   │   ├── predictions/    # Prediction model & scoring
│   │   ├── chat/           # ChatMessage model & moderation
│   │   └── ai/             # Gemini AI service package
│   ├── manage.py
│   └── requirements.txt
├── frontend/               # Reserved for Next.js app (Phase 8)
├── docker-compose.yml      # Optional local PostgreSQL 16 + Redis 7
├── .env.example            # Environment variable template (no real secrets)
├── ARCHITECTURE.md         # System architecture, ER diagram & protocols
└── README.md
```

## Local Setup (Phase 1)

```powershell
# 1. Copy environment template (optional for SQLite dev; required for Postgres/Redis/AI)
Copy-Item .env.example backend\.env

# 2. Create virtual environment & install dependencies
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

# 3. (Optional) Start local PostgreSQL & Redis via Docker
docker compose up -d

# 4. Run migrations & tests
cd backend
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py test

# 5. Start Daphne ASGI dev server
.\.venv\Scripts\python.exe manage.py runserver
# Health check: GET http://localhost:8000/api/health -> {"status": "ok"}
```

## API Endpoints (Implemented Through Phase 2)

### Health
- `GET /api/health` → `200 {"status": "ok"}`

### Authentication (JWT Bearer)
- `POST /api/auth/signup` (Public — always creates `FAN` user; ignores any submitted `role`)
  ```json
  { "email": "fan@example.com", "password": "StrongPassword123!", "name": "Test Fan" }
  ```
  Response (`201`):
  ```json
  { "token": "<JWT_ACCESS_TOKEN>", "user": { "id": "<uuid>", "name": "Test Fan", "email": "fan@example.com", "role": "FAN" } }
  ```
- `POST /api/auth/login` (Public — returns generic `401` on invalid credentials)
  ```json
  { "email": "fan@example.com", "password": "StrongPassword123!" }
  ```
  Response (`200`): same `{ "token", "user" }` format.
- `GET /api/auth/me` (Protected — requires `Authorization: Bearer <token>`)
  Response (`200`): `{ "user": { "id", "name", "email", "role" } }`

### Matches & Simulation (Phase 3)
- `GET /api/matches` (Public) — returns JSON array of matches from the database (`demo` ordered first, `[]` when empty), including `id`, `name`, `status`, `battingTeam`, `bowlingTeam`, `currentInnings`, `totalRuns`, `totalWickets`, `oversDisplay`, `runRate`, `requiredRunRate`, `targetRuns`, `oversLimit`, `lastSeq`, `resultSummary`.
- `GET /api/matches/:id/balls?since=<seq>` (Public) — returns `{ "balls": [...] }` containing every persisted delivery with `seq > since` ordered ascending (`404` unknown match, `400` invalid `since`). Optional `?limit=<1..1000>`.
- `POST /api/matches/:id/simulate` (Admin Bearer JWT only — `401` anonymous, `403` `FAN`, `409` non-`LIVE` match) — generates and persists one delivery using the same atomic engine as the background worker, ignoring any client-supplied scoring fields.

### AI Commentary & Ask the Match (Phase 7)
- **Async Commentary Worker:** `record_delivery()` never calls Gemini inline. Each committed ball enqueues a `PENDING` `AICommentary` record (1-to-1 with `Ball`), processed separately by:
  ```powershell
  cd backend
  .\.venv\Scripts\python.exe manage.py run_commentary_worker
  # Or process one batch and exit:
  .\.venv\Scripts\python.exe manage.py run_commentary_worker --once --batch-size 20
  ```
  Retries transient failures up to `COMMENTARY_MAX_RETRIES` (default `3`). When retries exhaust and `COMMENTARY_ALLOW_FALLBACK=true`, a factual template is stored with `status="FALLBACK"` and `model_name="deterministic-fallback"` (never misrepresented as AI).
- **Commentary WebSocket Event:** Published on `/ws?matchId=<id>` only after persistence as `{ "type": "commentary", "matchId": "demo", "seq": 105, "text": "...", "createdAt": "...", "source": "ai" | "fallback" }`. Pending/failed rows are never broadcast.
- `POST /api/matches/:id/ask` (Public) — accepts `{ "question": "..." }` (max `300` chars; ignores any client-supplied score/context). Builds deterministic match context from PostgreSQL (`scoreboard`, `topScorer`, `topWicketTaker`, `totalFours`, `totalSixes`, `lastFiveOvers`, `recentDeliveries`) and passes only that JSON to Gemini. Returns `200 {"answer": "..."}`, `400` invalid question, `404` unknown match, or controlled `503` if Gemini is unavailable.

### Fan Chat & Gemini Moderation (Phase 6)
- `GET /api/matches/:id/chat?limit=50` (Public) — returns `{ "matchId": "demo", "messages": [...] }` containing the newest accepted messages (default `50`, max `100`) ordered chronologically (`id`, `matchId`, `displayName`, `text`, `moderationStatus`, `createdAt`). No private user data exposed.
- `POST /api/matches/:id/chat` (Auth Bearer JWT — `FAN` or `ADMIN`)
  ```json
  { "text": "What a brilliant shot!" }
  ```
  - **Rate limit:** max **5 messages per user per 10 seconds** via atomic Redis Lua sliding window (HTTP `429` + `Retry-After` header). `DEBUG=true` allows a single-process fallback when `REDIS_URL` is unset; production (`DEBUG=false`) fails closed with `503`.
  - **Moderation:** Google Gemini (`google-genai` SDK) structured JSON output with `GEMINI_TIMEOUT_MS` (default `5000ms`). Blocked messages return HTTP `422` (`{"error": "message_rejected", "detail": "...", "category": "..."}`) and are never persisted or broadcast. Missing API key, timeouts, provider outages, or malformed responses fail closed with HTTP `503`. Rejected/failed attempts release the rate-limit slot.
  - **WebSocket event:** Accepted messages broadcast on `/ws?matchId=<id>` as `{ "type": "chat", "matchId": "demo", "message": { "id", "displayName", "text", "createdAt" } }` strictly after DB commit.

### Predictions & Leaderboard (Phase 5)
- `POST /api/matches/:id/predictions` (Auth Bearer JWT — `FAN` or `ADMIN`; `401` anonymous, `400` invalid input, `404` unknown match, `409` duplicate / over locked / match completed)
  ```json
  { "innings": 1, "over": 5, "bucket": "6-10" }
  ```
  Buckets: `0-5`, `6-10`, `11+`. Server locks predictions once any delivery (legal or illegal) exists for that over. Scoring: exact = `10`, adjacent = `3`, non-adjacent = `0`.
- `GET /api/matches/:id/leaderboard` (Public) — returns `{ "matchId": "demo", "rankings": [...] }` aggregated strictly from persisted `SCORED` predictions (`rank`, `userId`, `name`, `totalPoints`, `correctPredictions`, `totalPredictions`, `accuracy`). Never exposes emails or private user data.
- **WebSocket leaderboard update:** Broadcast on the existing `/ws` endpoint when an over completes and predictions are scored (`{ "type": "leaderboard", "matchId": "demo", "innings": 1, "over": 1, "actualRuns": 9, "actualBucket": "6-10", "rankings": [...] }`).

### Realtime WebSocket (Phase 4)
- `WS /ws?matchId=demo&since=0` (Public, read-only; production `wss://<domain>/ws?matchId=demo&since=0`)
  - Validates `matchId` (closes `4400` invalid, `4404` unknown) and `since` (default `0`, closes `4400` invalid/negative).
  - Replays all persisted deliveries with `seq > since` in bounded ascending batches, then atomically reconciles buffered live events with zero gaps or duplicates.
  - Message format (`type: "ball"`): flat contract fields (`seq`, `matchId`, `innings`, `over`, `ballNumber`, `batterRuns`, `extraRuns`, `totalRuns`, `extraType`, `isLegal`, `isWicket`, `dismissalType`, `striker`, `nonStriker`, `bowler`, `createdAt`) plus nested `ball` and `match` scoreboard snapshot.

## Seed Demo Match, Simulator Worker & Bootstrap Admin

```powershell
cd backend

# Idempotently seed the featured 'demo' match (safe to re-run)
.\.venv\Scripts\python.exe manage.py seed_demo_match

# Start Daphne ASGI server (serves HTTP + native WebSockets)
.\.venv\Scripts\daphne.exe -b 0.0.0.0 -p 8000 config.asgi:application

# Run the continuous ball simulator independently of browser traffic
# (uses Redis leader lock + channels_redis broadcast when REDIS_URL is set)
.\.venv\Scripts\python.exe manage.py run_demo_simulator --match-id demo --interval 2.5

# Optional always-on loop mode for 24/7 public demo deployment
.\.venv\Scripts\python.exe manage.py run_demo_simulator --match-id demo --interval 2.5 --loop

# Run the 50-client native WebSocket load test against a live ASGI server + Redis
.\.venv\Scripts\python.exe scripts\ws_load_test.py --url ws://localhost:8000/ws --match-id demo --clients 50 --since 0 --duration 15

# Optional live Redis Channels integration test
$env:TEST_REDIS_URL = "redis://localhost:6379/0"
.\.venv\Scripts\python.exe manage.py test apps.matches.tests_ws.RedisIntegrationWebSocketTests

# Securely bootstrap the single initial ADMIN account (requires ADMIN_BOOTSTRAP_SECRET >= 16 chars)
$env:ADMIN_BOOTSTRAP_SECRET = "replace-with-strong-random-secret"
$env:ADMIN_BOOTSTRAP_SECRET_CONFIRM = $env:ADMIN_BOOTSTRAP_SECRET
$env:BOOTSTRAP_ADMIN_EMAIL = "admin@yourdomain.com"
$env:BOOTSTRAP_ADMIN_NAME = "Match Admin"
$env:BOOTSTRAP_ADMIN_PASSWORD = "Use-A-Strong-Unique-Password!"
.\.venv\Scripts\python.exe manage.py bootstrap_admin
```

> No public HTTP admin signup endpoint exists. `bootstrap_admin` uses constant-time secret verification (`hmac.compare_digest`) and aborts if an `ADMIN` account already exists.

## Run Tests

```powershell
cd backend
.\.venv\Scripts\python.exe manage.py test --verbosity=2
```

## Frontend Setup (Next.js App Router — Phase 8)

```powershell
cd frontend

# 1. Copy frontend environment template
Copy-Item .env.example .env.local

# 2. Install dependencies
npm install

# 3. Start development server (http://localhost:3000)
npm run dev

# 4. Run checks & production build
npm run lint
npm run typecheck
npm run build
```

### Frontend Environment Variables (`frontend/.env.local`)
- `NEXT_PUBLIC_API_BASE_URL` — Django REST API base URL (e.g. `http://localhost:8000`)
- `NEXT_PUBLIC_WS_BASE_URL` — Native Channels WebSocket base URL (`ws://localhost:8000` locally, `wss://...` in production)
- `INTERNAL_API_BASE_URL` — Optional server-side override used by Next.js `HttpOnly` cookie BFF Route Handlers (defaults to `NEXT_PUBLIC_API_BASE_URL`)

### Local Development URLs (Full Stack)
- Frontend: `http://localhost:3000` (match centre: `http://localhost:3000/matches/demo`)
- Backend HTTP + WS: `http://localhost:8000` (`ws://localhost:8000/ws?matchId=demo&since=0`)
- Background Simulator: `cd backend; .\.venv\Scripts\python.exe manage.py run_demo_simulator --match-id demo --interval 2.5`
- Commentary Worker: `cd backend; .\.venv\Scripts\python.exe manage.py run_commentary_worker`

### Auth Strategy Note
The frontend authenticates via Next.js App Router Route Handlers (`/api/session/login`, `/api/session/signup`, `/api/session/me`, `/api/session/logout`) and protected proxy routes (`/api/proxy/matches/[id]/predictions`, `/api/proxy/matches/[id]/chat`). The Django JWT is stored strictly inside an `HttpOnly; SameSite=Lax` cookie (`Secure` in production) and is **never** placed in `localStorage` or exposed to browser JavaScript.

### QA, Security Audit & Verification Status (Phase 9)
- **Backend checks:** `manage.py check` (`0` issues), `makemigrations --check --dry-run` (`No changes detected`), `manage.py test` (**94 passed, 0 failed, 4 skipped**).
- **Frontend checks:** `npm run lint` (`0` errors/warnings), `npm run typecheck` (`0` errors), `npm run build` (`11/11` routes built cleanly).
- **Security hardening completed:**
  - `validateSameOrigin()` CSRF/Origin defense-in-depth added to all state-changing Next.js BFF Route Handlers (`/api/session/login`, `/signup`, `/logout`, `/api/proxy/matches/[id]/predictions`, `/chat`).
  - Strict `MATCH_ID_RE` validation added on Next.js proxy routes so arbitrary paths cannot reach `INTERNAL_API_BASE_URL`.
  - Production startup guard added in `config/settings.py`: when `DJANGO_DEBUG=false`, `DJANGO_SECRET_KEY` must be unique and `>= 32` characters, plus `SECURE_CONTENT_TYPE_NOSNIFF`, `X_FRAME_OPTIONS="DENY"`, `SECURE_PROXY_SSL_HEADER`, `SESSION_COOKIE_SECURE`, and `CSRF_COOKIE_SECURE`.
  - Secret scan (`git grep`) found zero committed API keys or private keys.
- **`npm audit` status:** 2 transitive advisories (1 moderate, 1 high) in `postcss <= 8.5.22` bundled inside `next@15.5.31`. Build-time CSS tooling only (not exposed to user-supplied CSS at runtime); safe upgrade requires major `next@16` bump (deliberately not forced via `--force`).
- **50-Client WebSocket Load Test (Single-Process Daphne / `InMemoryChannelLayer`):**
  - `50/50` connected in `0.64s`, `0` failed, `150/150` replayed ball messages (`seq 1–3`), `0` missing gaps, `0` duplicates, `0` out-of-order.
  - Note: live Redis-backed pub/sub latency test (`ws_load_test.py` with active simulator + `REDIS_URL`) has **not** yet been run in this local environment.
- **Unverified Infrastructure Prerequisites (Required Before Public Production Sign-Off):**
  - PostgreSQL (`DATABASE_URL` — Neon) migrations & concurrency tests (`test_postgresql_*`).
  - Live Redis (`REDIS_URL`) Channels fan-out & Lua chat rate-limiter tests (`TEST_REDIS_URL`).
  - Live Gemini (`GEMINI_API_KEY`) moderation, commentary, and Ask the Match smoke tests.
  - Interactive browser/responsive audit (`1440px` / `1024px` / `390px`) via Playwright or Chrome DevTools (not installed/enabled locally).

## Development Phases

- [x] **Phase 1:** Repository setup, architecture, Django project, models, migrations, `/api/health`
- [x] **Phase 2:** REST API authentication (signup/login/me/JWT), RBAC, admin bootstrap, demo seed, `GET /api/matches`
- [x] **Phase 3:** Cricket scoring engine, atomic `seq` generator, scoreboard, `run_demo_simulator` worker (Redis lock), `GET /api/matches/:id/balls`, admin `POST /api/matches/:id/simulate`
- [x] **Phase 4:** Native Django Channels WebSocket `/ws?matchId=<id>&since=<seq>`, race-free replay/buffer reconciliation, post-commit broadcast, 50-client load script
- [x] **Phase 5:** Over predictions, authoritative Match-locked over locking, idempotent scoring (10/3/0), public leaderboard API, WS leaderboard broadcast
- [x] **Phase 6:** Fan chat API, atomic Redis Lua rate limiting (5/10s), fail-closed Gemini moderation (`422` / `503`), WS `chat` broadcast
- [x] **Phase 7:** Async PostgreSQL-queued Gemini ball commentary worker, WS `commentary` event, DB-grounded `POST /api/matches/:id/ask`
- [x] **Phase 8:** Premium dark mobile-first Next.js frontend (`/`, `/matches/[id]`, `/login`, `/signup`) with `HttpOnly` cookie BFF auth & shared WS hook
- [x] **Phase 9:** Security audit, BFF CSRF/Origin & production `SECRET_KEY` hardening, `npm audit`, 50-client Daphne WS load test
- [ ] **Phase 10:** Production deployment (Vercel + Render + Neon + Redis) & final docs
