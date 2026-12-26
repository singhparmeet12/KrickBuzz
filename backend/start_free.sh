#!/usr/bin/env bash
# Single-service startup script for Render Free tier.
# Launches the Redis-locked simulator worker and durable PostgreSQL commentary
# worker as managed child processes alongside Daphne ASGI.
# For paid multi-service deployments, run each worker as its own Render Worker.
set -euo pipefail

python manage.py migrate --noinput
python manage.py seed_demo_match

SIM_PID=""
COMM_PID=""

cleanup() {
  echo "[start_free] Shutting down background workers..."
  if [[ -n "$SIM_PID" ]]; then kill -TERM "$SIM_PID" 2>/dev/null || true; fi
  if [[ -n "$COMM_PID" ]]; then kill -TERM "$COMM_PID" 2>/dev/null || true; fi
  wait "$SIM_PID" "$COMM_PID" 2>/dev/null || true
}
trap cleanup SIGTERM SIGINT EXIT

python manage.py run_demo_simulator --match-id "${SIMULATOR_MATCH_ID:-demo}" --interval "${SIMULATOR_INTERVAL_SECONDS:-2.5}" --loop --wait-for-lock &
SIM_PID=$!

python manage.py run_commentary_worker --poll-seconds "${COMMENTARY_WORKER_POLL_SECONDS:-1.0}" --batch-size 10 &
COMM_PID=$!

echo "[start_free] Started simulator (PID=$SIM_PID) and commentary worker (PID=$COMM_PID)."
daphne -b 0.0.0.0 -p "${PORT:-8000}" config.asgi:application
