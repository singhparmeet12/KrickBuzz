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
| `GET /api/matches/:id/balls?since=<seq>` | Public | 3 | Balls with `seq > since`, ascending |
| `POST /api/matches/:id/simulate` | Admin | 3 | Admin-only manual simulation trigger |
| `WS /ws?matchId=<id>&since=<seq>` | Public (read) / Auth (chat) | 4 | Native WebSocket ball fan-out + replay |
| `POST /api/matches/:id/predictions` | Auth | 5 | Submit locked-safe over bucket prediction |
| `GET /api/matches/:id/leaderboard` | Public | 5 | Persisted prediction leaderboard |
| `POST /api/matches/:id/chat` | Auth | 6 | Rate-limited (5/10s) + AI-moderated chat (`422` if abusive) |
| `POST /api/matches/:id/ask` | Public | 7 | Grounded Gemini Q&A backed strictly by DB queries |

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

## 6. Sequence Generation & WebSocket Reconnection Algorithm (Phases 3–4)

### Strictly Increasing Sequence Numbers
Every delivery is persisted inside a single PostgreSQL transaction using `SELECT ... FOR UPDATE` on the `Match` row:
1. Lock the `Match` row (`select_for_update()`).
2. Increment `match.last_seq += 1` and assign `ball.seq = match.last_seq`.
3. Compute `over_number`, `ball_number`, legal-ball updates, extras, wickets, and run totals.
4. Persist `Ball` and updated `Match` atomically.
5. Only **after commit** (`transaction.on_commit`), broadcast `{"type": "ball", "seq": ball.seq, ...}` to the Redis channel layer group `match_<id>`.

### Race-Free Replay Algorithm (`since=N`)
1. Client connects to `/ws?matchId=demo&since=N`.
2. Consumer joins channel group `match_demo` **first** and switches into buffering mode (`buffer = []`).
3. Consumer queries PostgreSQL for all `Ball` rows with `seq > N` ordered by `seq ASC`, sends them, and records `last_sent_seq`.
4. Consumer drains `buffer` sorted by `seq ASC`, skipping any event with `seq <= last_sent_seq`.
5. Consumer transitions to direct live mode, ignoring any duplicate `seq <= last_sent_seq`.

---

## 7. Prediction Scoring Rules (Phase 5)
Buckets: `0-5`, `6-10`, `11+` (ordered indices `0, 1, 2`).
- Exact match (`|pred_idx - actual_idx| == 0`): **10 points**
- Adjacent bucket (`|pred_idx - actual_idx| == 1`): **3 points**
- Non-adjacent (`|pred_idx - actual_idx| == 2`): **0 points**

Scoring executes inside a transaction selecting only `status != 'SCORED'` rows with `select_for_update()`, guaranteeing idempotency (never scored twice).

---

## 8. AI Grounding & Security Strategy (Phases 6–7)
- **Commentary**: Asynchronous job per persisted ball, never blocking broadcast. Fallback commentary is explicitly stored with `status="FALLBACK"` and `model_name="deterministic-fallback"`.
- **Ask the Match**: Deterministic intent/data fetcher queries PostgreSQL first and sends ONLY retrieved JSON facts to Gemini. Unsupported questions receive an explicit refusal stating the match data does not contain the answer.
- **Moderation**: Gemini policy check with timeout and documented deterministic keyword fallback. Blocked messages return HTTP `422` and are never persisted or broadcast.
- **Security**: `BCryptSHA256PasswordHasher`, HS256 JWT with expiration, CORS allowlist, Redis-backed rate limiting, strict server-side RBAC (`FAN` cannot call admin endpoints or self-assign `ADMIN`), 1 MB upload cap, parameterized Django ORM queries, no committed secrets.

---

## 9. Scaling Considerations & Known Limitations
- **Multiple backend instances**: Redis channel layer fans out broadcasts across workers; Redis distributed lock ensures only one `run_simulator` leader generates deliveries for `demo`.
- **Local dev fallback**: When `DATABASE_URL` or `REDIS_URL` is unset in local development (`DJANGO_DEBUG=true`), settings fall back to SQLite and `InMemoryChannelLayer` so tests and local inspection work without local Docker/Postgres/Redis. Production (`DJANGO_DEBUG=false`) enforces `DATABASE_URL`.
