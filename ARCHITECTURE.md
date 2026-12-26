# Krikbuzz Live — Architecture Documentation

## 1. Authoritative Technology Stack

Per the project's authoritative stack specification (Section 2), Krikbuzz Live uses:

| Layer | Technology |
|---|---|
| Frontend (Phase 8) | Next.js (App Router), React, TypeScript, Tailwind CSS, Framer Motion, Lucide icons |
| Backend | Python, Django, Django REST Framework, Django Channels, Daphne ASGI |
| Database | PostgreSQL (Neon PostgreSQL in production), Django ORM |
| Realtime | Native WebSocket via Django Channels (`/ws?matchId=<id>&since=<seq>`) + Redis (`channels_redis`) |
| Auth | Custom Django `User` model, Simple JWT (Bearer HS256), `BCryptSHA256PasswordHasher`, RBAC (`FAN` / `ADMIN`) |
| Background Work | Dedicated Django management command (`run_simulator`) with Redis distributed lock + async AI commentary worker |
| AI | Google Gemini via official `google-genai` Python SDK |

> **Stack Note:** All backend components are strictly Python/Django/PostgreSQL/Redis. No Node.js, Express.js, Prisma, or Socket.IO is used on the backend. Both live deliveries and fan chat use native Django Channels WebSockets.

---

## 2. System Architecture Diagram

```mermaid
flowchart LR
    subgraph Clients["Clients"]
        WEB["Next.js Web App (Vercel)"]
        TEST["WS / REST Evaluators"]
    end

    subgraph Backend["Python ASGI Backend (Render / Always-On)"]
        DAPHNE["Daphne ASGI Server"]
        DRF["Django REST Framework (/api/*)"]
        WS["Django Channels Native WS (/ws)"]
        SIM["Simulator Worker (run_simulator)"]
        AI["AI Services (Commentary / Moderation / Ask)"]
    end

    subgraph Infra["Managed Infrastructure"]
        PG["PostgreSQL (Neon)"]
        REDIS["Redis (Channel Layer + Locks + Rate Limits)"]
        GEMINI["Google Gemini API"]
    end

    WEB -- "HTTPS REST" --> DAPHNE
    WEB -- "WSS /ws?matchId=demo&since=N" --> DAPHNE
    TEST -- "REST / WSS" --> DAPHNE

    DAPHNE --> DRF
    DAPHNE --> WS

    DRF --> PG
    DRF --> REDIS
    DRF --> AI
    WS --> PG
    WS --> REDIS

    SIM -- "1. Acquire Lock" --> REDIS
    SIM -- "2. Persist Ball (Atomic seq)" --> PG
    SIM -- "3. Broadcast Event" --> REDIS
    REDIS -- "Fan-out" --> WS
    SIM -- "4. Async Queue" --> AI

    AI -- "Grounded Context / Prompt" --> GEMINI
    AI -- "Read Stats / Save Commentary" --> PG
```

---

## 3. Database Entity-Relationship Diagram

```mermaid
erDiagram
    USERS {
        uuid id PK
        string name
        string email UK
        string password "bcrypt_sha256 hash"
        string role "FAN or ADMIN"
        boolean is_active
        boolean is_staff
        datetime created_at
    }

    MATCHES {
        string id PK "e.g. demo"
        string name
        string status "UPCOMING | LIVE | INNINGS_BREAK | COMPLETED"
        string team_a
        string team_b
        string batting_team
        string bowling_team
        smallint current_innings "1 or 2"
        smallint overs_limit
        int first_innings_runs "nullable"
        int target_runs "nullable"
        int total_runs
        smallint total_wickets "0..10"
        int legal_balls
        int extras_total
        int last_seq "monotonic counter"
        string current_striker
        string current_non_striker
        string current_bowler
        datetime created_at
        datetime updated_at
    }

    BALLS {
        uuid id PK
        string match_id FK
        smallint innings "1 or 2"
        int seq "unique per match"
        smallint over_number "1-indexed"
        smallint ball_number "1..6"
        smallint batter_runs
        smallint extra_runs
        smallint total_runs "batter_runs + extra_runs"
        string extra_type "WIDE | NO_BALL | BYE | LEG_BYE | null"
        boolean is_legal
        boolean is_wicket
        string dismissal_type "nullable"
        string striker
        string non_striker
        string bowler
        datetime created_at
    }

    AI_COMMENTARY {
        uuid id PK
        uuid ball_id FK "unique (1-to-1)"
        text text
        string status "PENDING | GENERATED | FALLBACK | FAILED"
        string model_name
        string error_message
        smallint retry_count
        datetime created_at
        datetime updated_at
    }

    PREDICTIONS {
        uuid id PK
        uuid user_id FK
        string match_id FK
        smallint innings "1 or 2"
        smallint over_number
        string bucket "0-5 | 6-10 | 11+"
        smallint points "null | 0 | 3 | 10"
        string status "PENDING | LOCKED | SCORED"
        datetime created_at
        datetime scored_at "nullable"
    }

    CHAT_MESSAGES {
        uuid id PK
        uuid user_id FK
        string match_id FK
        text text
        string moderation_status "APPROVED | FALLBACK_APPROVED"
        datetime created_at
    }

    MATCHES ||--o{ BALLS : "has"
    BALLS ||--o| AI_COMMENTARY : "has one"
    USERS ||--o{ PREDICTIONS : "submits"
    MATCHES ||--o{ PREDICTIONS : "receives"
    USERS ||--o{ CHAT_MESSAGES : "sends"
    MATCHES ||--o{ CHAT_MESSAGES : "contains"
```

### Critical Integrity Constraints
- `users.email` is unique and normalized lowercase.
- `users.role` is constrained to `FAN` or `ADMIN`.
- `balls (match_id, seq)` is unique; `seq >= 1`; `innings IN (1, 2)`; `total_runs = batter_runs + extra_runs`.
- `ai_commentary.ball_id` is unique (OneToOneField), enforcing at most one commentary record per persisted ball.
- `predictions (user_id, match_id, innings, over_number)` is unique; `bucket IN ('0-5', '6-10', '11+')`; `points IS NULL OR points IN (0, 3, 10)`.
- `chat_messages` reference valid `users` and `matches`; abusive messages rejected with HTTP 422 are never inserted.

---

## 4. Backend Application Boundaries

```text
backend/
├── manage.py
├── requirements.txt
├── config/
│   ├── settings.py          # Environment-driven configuration
│   ├── urls.py              # Exact API contract route mounting
│   ├── asgi.py              # Daphne + Django Channels ProtocolTypeRouter
│   └── wsgi.py
└── apps/
    ├── core/                # /api/health, shared utilities, base tests
    ├── accounts/            # Custom User model (bcrypt + RBAC), auth (Phase 2)
    ├── matches/             # Match, Ball, AICommentary, services/ (Phase 3-4)
    ├── predictions/         # Prediction model, scoring, leaderboard (Phase 5)
    ├── chat/                # ChatMessage model, rate limit, WS fan-out (Phase 6)
    └── ai/                  # Gemini services: moderation, commentary, ask (Phase 6-7)
```

Business logic lives inside `apps/<app>/services/` modules rather than DRF views or serializers so every rule is testable and easy to explain during walkthroughs.

---

## 5. Planned REST & WebSocket Contracts (Phases 2–7)

| Method & Path | Auth | Phase | Description |
|---|---|---|---|
| `GET /api/health` | Public | 1 (Done) | Returns `{"status": "ok"}` |
| `POST /api/auth/signup` | Public | 2 (Done) | Always creates `FAN` user; returns JWT `token` + `user` |
| `POST /api/auth/login` | Public | 2 (Done) | Returns JWT `token` + `user`; generic `401` on failure |
| `GET /api/auth/me` | Auth | 2 (Done) | Returns authenticated user's public profile |
| `GET /api/matches` | Public | 2 (Done) | Lists matches from DB (`demo` first; `[]` when empty) |
| `GET /api/matches/:id/balls?since=<seq>` | Public | 3 (Done) | Balls with `seq > since`, ascending; optional `limit` |
| `POST /api/matches/:id/simulate` | Admin | 3 (Done) | Admin-only manual single-ball simulation |
| `WS /ws?matchId=<id>&since=<seq>` | Public (read-only) | 4 (Done) | Native WebSocket ball fan-out + race-free DB replay |
| `POST /api/matches/:id/predictions` | Auth | 5 (Done) | Submit Match-locked over bucket prediction (`409` if locked/dup) |
| `GET /api/matches/:id/leaderboard` | Public | 5 (Done) | Persisted `SCORED` prediction rankings (no private data) |
| `GET /api/matches/:id/chat` | Public | 6 (Done) | Bounded accepted chat history (`limit` default 50, max 100) |
| `POST /api/matches/:id/chat` | Auth | 6 (Done) | Atomic Redis rate-limit (5/10s) + fail-closed Gemini moderation (`422`/`503`) |
| `POST /api/matches/:id/ask` | Public | 7 (Done) | Grounded Gemini Q&A backed strictly by DB queries (`503` fail-closed) |

### Authentication & RBAC Flow (Phase 2)
- **Signup & Login:** `SignupView` and `LoginView` disable DRF auth classes so stale `Authorization` headers never block login/registration. Emails are trimmed and lowercased.
- **Role Enforcement:** Public signup omits `role`, `is_staff`, and `is_superuser` from `SignupSerializer` and hard-sets `role=User.Role.FAN` in `services.register_fan()`.
- **Reusable Permissions (`apps/core/permissions.py`):**
  - `IsAuthenticatedUser`: requires authenticated, active DB user.
  - `IsAdminRole`: checks `request.user.role == User.Role.ADMIN` directly on the DB user loaded by SimpleJWT (forged JWT claims or client headers are never trusted).
  - `IsFanOrAdmin`: requires authenticated active `FAN` or `ADMIN`.
- **Anti-Enumeration & Timing:** Unknown emails run a dummy password check and return the exact same `401 "Invalid email or password."` error as wrong passwords.
- **Admin Bootstrap:** CLI management command `bootstrap_admin` verifies `ADMIN_BOOTSTRAP_SECRET` (`>= 16` chars) with `hmac.compare_digest()` and refuses to run if any `ADMIN` already exists. No HTTP admin signup endpoint exists.

---

## 6. Sequence Generation, Simulator Engine & WebSocket Replay (Phases 3–4)

### Cricket Engine Separation (`apps/matches/services/`)
- `lineups.py`: Team batting orders (11 batters) and 5-bowler rotations.
- `delivery_generator.py`: Weighted T20 outcome generator (`DeliverySpec`), injectable `random.Random` for deterministic tests.
- `cricket_rules.py`: Pure validator/rules engine (`apply_delivery_rules`) covering dots, singles, doubles, triples, fours, sixes, wides, no-balls, byes, leg byes, 5 dismissal types, strike rotation, over endings, bowler changes, and innings end checks.
- `scoreboard.py`: `Decimal`-precision run rate & required run rate, integer `divmod` overs notation, plus `recompute_innings_totals` consistency auditor.
- `match_service.py`: Atomic `record_delivery()` transaction, `transition_to_second_innings()`, `reset_demo_match_for_new_loop()` (preserves monotonic `last_seq`), and `DeliveryEvent` contract (`to_ws_message()`) invoked strictly via `transaction.on_commit()`.
- `leader_lock.py`: `RedisLeaderLock` (`SET NX EX` + atomic Lua renew/release scripts). `LocalDevNoOpLock` is permitted only when `DJANGO_DEBUG=true` and `REDIS_URL` is unset.

### Known Cricket Rule Simplifications (Phase 3)
- On wickets (including run-outs), the striker is replaced by the next batter in the order (non-striker run-out selection is simplified).
- Free-hit deliveries after no-balls are not tracked.
- Overthrows, retired hurt, and dead-ball/penalty-run edge cases are out of scope.
- Individual batter/bowler career or innings cards are not stored in separate tables yet (derived from `Ball` history in Phase 7 Ask the Match / UI).

### Strictly Increasing Sequence Numbers
Every delivery is persisted inside a single PostgreSQL transaction using `SELECT ... FOR UPDATE` on the `Match` row:
1. Lock the `Match` row (`select_for_update()`).
2. Increment `match.last_seq += 1` and assign `ball.seq = match.last_seq`.
3. Compute `over_number`, `ball_number`, legal-ball updates, extras, wickets, and run totals.
4. Persist `Ball` and updated `Match` atomically.
5. Only **after commit** (`transaction.on_commit`), fire `on_persisted(event)` (Phase 4 attaches Django Channels broadcast to Redis group `match_<id>`).

> **PostgreSQL vs SQLite:** SQLite does not enforce row-level `SELECT ... FOR UPDATE` concurrency semantics. The threaded collision test (`test_postgresql_concurrent_sequence_allocation_has_no_collisions`) is gated with `@skipUnless(connection.vendor == "postgresql")` and must be executed against PostgreSQL/Neon to verify multi-writer locking.

### Always-On Simulator & Daphne ASGI Operations
- **Web/WS Server:** `daphne -b 0.0.0.0 -p $PORT config.asgi:application` serves both DRF HTTP routes and native `/ws` WebSocket connections.
- **Background Worker:** `python manage.py run_demo_simulator --match-id demo --interval 2.5 --loop` runs as a dedicated always-on worker connected to the same `DATABASE_URL` and `REDIS_URL`. Redis leader locking guarantees only one active simulator writes to `demo` even during rolling deploys.
- **Channels Publisher (`apps/matches/realtime.py`):** Invoked exclusively inside `transaction.on_commit(...)` via `on_persisted` so rolled-back deliveries are never published and Redis failures are logged without aborting persistence.
- **Race-Free Consumer (`apps/matches/consumers.py`):** Sets `_replaying = True` before calling `group_add`, streams persisted rows with `seq > since` in bounded batches (`REPLAY_BATCH_SIZE = 200`), drains buffered live events sorted by `seq` while deduplicating `<= _last_sent_seq`, and flips `_replaying = False` synchronously with no intervening `await`.
- **Production Verification Requirements:** Local automated tests run on `InMemoryChannelLayer` + SQLite; live Redis (`channels_redis`), PostgreSQL row locking, and 50-client Redis-backed Daphne load testing (`backend/scripts/ws_load_test.py`) must be executed against running PostgreSQL and Redis instances.

### Production Deployment Topology (Phase 10)
- **Frontend (Vercel):** Next.js 15 App Router (`frontend/vercel.json`) communicating with Django via `NEXT_PUBLIC_API_BASE_URL` (HTTPS REST), `NEXT_PUBLIC_WS_BASE_URL` (WSS `/ws`), and server-side `HttpOnly` cookie BFF Route Handlers (`INTERNAL_API_BASE_URL`).
- **Backend (Render Blueprint — `render.yaml`):** Three independent Python 3.13 services:
  1. `krikbuzz-api` — Daphne ASGI (`daphne -b 0.0.0.0 -p $PORT config.asgi:application`), `preDeployCommand: python manage.py migrate --noinput && python manage.py seed_demo_match`, health check `/api/health`.
  2. `krikbuzz-simulator` — Dedicated single-leader worker (`python manage.py run_demo_simulator --match-id demo --interval 2.5 --loop`) guarded by Redis distributed locking (never run inside Daphne web workers).
  3. `krikbuzz-commentary-worker` — Dedicated async commentary worker (`python manage.py run_commentary_worker --poll-seconds 1.0 --batch-size 10`) draining PostgreSQL's `AICommentary` queue.
- **Neon PostgreSQL Connection Guidance:** Prefer the **direct** (non-pooled) connection string for migrations and `SELECT ... FOR UPDATE` row-locking workloads. If using a Neon `-pooler` (PgBouncer transaction mode) URL, keep `DB_CONN_MAX_AGE=0` (configured by default in `render.yaml`).
- **Hard Production Guards (`DJANGO_DEBUG=false`):** Startup raises `RuntimeError` if `DJANGO_SECRET_KEY` is the dev default or `<32` chars, if `JWT_SECRET < 32` chars, if `DATABASE_URL` is unset, or if `REDIS_URL` is unset (zero SQLite or `InMemoryChannelLayer` production fallback).

### Verified vs. Unverified Production Capabilities
| Capability | Status | Details |
|---|---|---|
| Backend models, rules, REST APIs, RBAC, scoring, chat/AI logic | **Verified (local)** | `manage.py check`, `makemigrations --check --dry-run`, `94 passed, 0 failed, 4 skipped` |
| Production deploy checks (`check --deploy`) | **Verified (local config)** | Validated with `DJANGO_DEBUG=false` and placeholder prod env vars |
| Frontend lint, typecheck, production build | **Verified (local)** | `eslint` `0` errors, `tsc --noEmit` `0` errors, `next build` `11/11` routes |
| Single-process Daphne WS replay (50 concurrent clients) | **Verified (local, no Redis)** | `50/50` connected in `0.64s`, `0` gaps/dupes/ordering errors |
| Live Neon PostgreSQL migrations & concurrency locking | **Unverified** | Requires cloud/local PostgreSQL (`test_postgresql_*` skipped) |
| Live Redis pub/sub & Lua rate limiting | **Unverified** | Requires `REDIS_URL` / `TEST_REDIS_URL` (skipped locally) |
| Live Gemini API moderation, commentary & Ask the Match | **Unverified** | All automated tests mock `google-genai` |
| Live 50-client WS broadcast latency over Redis + simulator | **Unverified** | Requires deployed Daphne + Redis + running simulator |
| Interactive browser/responsive audit (`1440`/`1024`/`390px`) | **Unverified** | Playwright & Chrome remote debugging unavailable locally |

### Race-Free Replay Algorithm (`since=N`)
1. Client connects to `/ws?matchId=demo&since=N`.
2. Consumer joins channel group `match_demo` **first** and switches into buffering mode (`buffer = []`).
3. Consumer queries PostgreSQL for all `Ball` rows with `seq > N` ordered by `seq ASC`, sends them, and records `last_sent_seq`.
4. Consumer drains `buffer` sorted by `seq ASC`, skipping any event with `seq <= last_sent_seq`.
5. Consumer transitions to direct live mode, ignoring any duplicate `seq <= last_sent_seq`.

---

## 7. Prediction Locking, Scoring & Idempotency (Phase 5)
Buckets: `0-5`, `6-10`, `11+` (ordered indices `0, 1, 2`), evaluated against total runs scored in the complete over **including all extras**.
- Exact match (`|pred_idx - actual_idx| == 0`): **10 points**
- Adjacent bucket (`|pred_idx - actual_idx| == 1`): **3 points**
- Non-adjacent (`|pred_idx - actual_idx| == 2`): **0 points**

### Authoritative Locking & Race Safety
- `submit_prediction()` locks the `Match` row (`select_for_update()`) inside `transaction.atomic()` — the same row lock acquired by `record_delivery()`.
- An over is considered started (and locked) once **any** `Ball` row (legal or illegal, e.g., a wide) exists for `(match_id, innings, over_number)`.
- Database constraint `uniq_prediction_user_match_innings_over` prevents duplicates under concurrency (mapped to HTTP `409`).
- When the first delivery of an over commits, `PENDING` predictions transition to `LOCKED`.

### Idempotent Scoring & Audit Trail
- An over completes only when **6 legal deliveries** (`is_legal=True`) exist for `(match_id, innings, over_number)`.
- `score_completed_over()` locks `Match` and selects only `Prediction` rows with `status != 'SCORED'` using `select_for_update()`. It persists `points`, `actual_runs`, `actual_bucket`, `status='SCORED'`, and `scored_at` atomically.
- Repeated calls, retries, or concurrent workers see zero unscored rows and return `None` — points can never be awarded twice.
- Post-commit, `publish_leaderboard_event()` broadcasts `{ "type": "leaderboard", "matchId": ..., "rankings": [...] }` over the existing `/ws` channel group; Redis failures are caught/logged and never roll back scoring.

> **PostgreSQL Verification Status:** Concurrent prediction submission and concurrent idempotent scoring tests (`test_postgresql_concurrent_prediction_and_scoring`) are gated with `@skipUnless(connection.vendor == "postgresql")` and must be verified against PostgreSQL/Neon.

---

### Fan Chat, Atomic Rate Limiting & Fail-Closed Moderation (Phase 6)
- **Rate Limiter (`apps/chat/services/rate_limit.py`):** Redis Sorted Set (`ZSET`) sliding window driven by an atomic Lua script (`5` messages / `10s` per authenticated `user_id`). Reserves a unique member token before moderation; releases it on `422` (blocked), `503` (outage), or DB failure so failed attempts do not consume accepted-message quota. When `DJANGO_DEBUG=false`, missing/unreachable Redis fails closed with `503` (in-memory fallback is `DEBUG=true` only).
- **Gemini Moderation (`apps/ai/services/moderation.py`):** Uses official `google-genai` SDK with `types.HttpOptions(timeout=GEMINI_TIMEOUT_MS)` and Pydantic-validated JSON schema (`decision`: `allowed|blocked`, `reason_category`). Allows harmless cricket banter while blocking hate speech, harassment, threats, sexual harassment, severe abuse, and spam. Missing key, timeout, API errors, or malformed JSON fail closed with HTTP `503`. Blocked messages return HTTP `422` and are never persisted or broadcast.
- **Realtime Broadcast:** Post-commit `transaction.on_commit()` publishes `{ "type": "chat", "matchId": ..., "message": { "id", "displayName", "text", "createdAt" } }` to the existing `/ws` match group via `MatchConsumer.chat_event`. Redis publish failures are logged without rolling back persisted messages.

### Async Ball Commentary & Grounded Ask the Match (Phase 7)
- **Non-blocking Commentary Queue (`apps/ai/services/commentary.py`):** `publish_delivery_event` only inserts a `PENDING` `AICommentary` row (`OneToOneField` to `Ball`) after commit — zero Gemini calls occur in `record_delivery()`. A separate worker (`python manage.py run_commentary_worker`) claims pending rows, calls Gemini outside any DB lock (`GEMINI_TIMEOUT_MS`), retries up to `COMMENTARY_MAX_RETRIES` (default `3`), and atomically saves either `GENERATED` (AI) or `FALLBACK` (`model_name='deterministic-fallback'`) before broadcasting `{ "type": "commentary", "matchId", "seq", "text", "createdAt", "source" }` on `/ws`. Failed/pending rows are never broadcast.
- **Ask the Match Grounding (`apps/ai/services/ask_the_match.py`):** Deterministically calculates `scoreboard`, `topScorer`, `topWicketTaker` (excluding run-outs), `totalFours`, `totalSixes`, `totalBoundaries`, `lastFiveOvers`, and `recentDeliveries` in Python from persisted `Match`/`Ball` rows. Sends ONLY that JSON to Gemini (`temperature=0.0`) with strict instructions to refuse unavailable stats (toss, weather, pitch, career records). Missing API key, timeouts, provider outages, or empty responses fail closed with HTTP `503`.
- **Known Limitations:** Commentary uses a durable PostgreSQL polling queue (zero extra infra beyond Postgres); high-volume deployments can swap the queue transport to Redis Streams/Celery without changing `process_commentary_job()`.

## 8. AI Grounding & Security Strategy (Phases 6–7)
- **Commentary**: Asynchronous job per persisted ball, never blocking broadcast. Fallback commentary is explicitly stored with `status="FALLBACK"` and `model_name="deterministic-fallback"`.
- **Ask the Match**: Deterministic intent/data fetcher queries PostgreSQL first and sends ONLY retrieved JSON facts to Gemini. Unsupported questions receive an explicit refusal stating the match data does not contain the answer.
- **Moderation**: Gemini policy check with timeout and documented deterministic keyword fallback. Blocked messages return HTTP `422` and are never persisted or broadcast.
- **Security**: `BCryptSHA256PasswordHasher`, HS256 JWT with expiration, CORS allowlist, Redis-backed rate limiting, strict server-side RBAC (`FAN` cannot call admin endpoints or self-assign `ADMIN`), 1 MB upload cap, parameterized Django ORM queries, no committed secrets.

---

## 9. Scaling Considerations & Known Limitations
- **Multiple backend instances**: Redis channel layer fans out broadcasts across workers; Redis distributed lock ensures only one `run_simulator` leader generates deliveries for `demo`.
- **Local dev fallback**: When `DATABASE_URL` or `REDIS_URL` is unset in local development (`DJANGO_DEBUG=true`), settings fall back to SQLite and `InMemoryChannelLayer` so tests and local inspection work without local Docker/Postgres/Redis. Production (`DJANGO_DEBUG=false`) enforces `DATABASE_URL`.
