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

## Development Phases

- [x] **Phase 1:** Repository setup, architecture, Django project, models, migrations, `/api/health`
- [ ] **Phase 2:** REST API authentication (signup/login/JWT), RBAC, matches list
- [ ] **Phase 3:** Ball simulator (`demo`), atomic sequence generator, scoreboard, `GET /api/matches/:id/balls`
- [ ] **Phase 4:** Native WebSocket `/ws?matchId=<id>&since=<seq>` fan-out & race-free replay
- [ ] **Phase 5:** Over predictions, locking, idempotent scoring & leaderboard
- [ ] **Phase 6:** Fan chat, rate limiting (5/10s) & Gemini moderation (`422` block)
- [ ] **Phase 7:** Async Gemini ball commentary & grounded Ask the Match
- [ ] **Phase 8:** Premium dark mobile-first Next.js frontend
- [ ] **Phase 9:** Full automated test suite, 50-client WS load test & security review
- [ ] **Phase 10:** Production deployment (Vercel + Render + Neon + Redis) & final docs
