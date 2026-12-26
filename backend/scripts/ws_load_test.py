#!/usr/bin/env python
"""
Reproducible 50-client native WebSocket load test for Krikbuzz Live.

Connects N concurrent WebSocket clients to `/ws?matchId=<id>&since=<seq>` on a
LIVE Daphne ASGI server (with Redis + running simulator worker in production),
and measures:
- Connection success & failure count
- Received message counts
- Missing sequence gaps
- Duplicate sequence numbers
- Out-of-order deliveries
- Delivery latency percentiles (p50, p95, p99, max) using ball `createdAt`

Usage:
    python scripts/ws_load_test.py --url ws://localhost:8000/ws --match-id demo --clients 50 --since 0 --duration 15
"""

import argparse
import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import sys
import time

import websockets


@dataclass
class ClientResult:
    client_id: int
    connected: bool = False
    error: str | None = None
    seqs: list[int] = field(default_factory=list)
    duplicates: int = 0
    out_of_order: int = 0
    latencies_ms: list[float] = field(default_factory=list)


def _percentile(sorted_values: list[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    idx = int(round((pct / 100.0) * (len(sorted_values) - 1)))
    idx = max(0, min(idx, len(sorted_values) - 1))
    return sorted_values[idx]


async def _run_client(
    client_id: int,
    ws_url: str,
    duration_seconds: float,
    min_balls: int | None,
) -> ClientResult:
    result = ClientResult(client_id=client_id)
    seen: set[int] = set()
    last_seq: int | None = None
    deadline = time.monotonic() + duration_seconds

    try:
        async with websockets.connect(ws_url, open_timeout=10, close_timeout=5) as ws:
            result.connected = True
            while time.monotonic() < deadline:
                if min_balls is not None and len(result.seqs) >= min_balls:
                    break
                remaining = max(deadline - time.monotonic(), 0.1)
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
                except asyncio.TimeoutError:
                    break

                payload = json.loads(raw)
                if payload.get("type") != "ball":
                    continue

                seq = payload.get("seq")
                if not isinstance(seq, int):
                    continue

                if seq in seen:
                    result.duplicates += 1
                seen.add(seq)

                if last_seq is not None and seq <= last_seq:
                    result.out_of_order += 1
                last_seq = seq if last_seq is None else max(last_seq, seq)
                result.seqs.append(seq)

                created_at = payload.get("createdAt")
                if isinstance(created_at, str):
                    try:
                        event_dt = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
                        if event_dt.tzinfo is None:
                            event_dt = event_dt.replace(tzinfo=timezone.utc)
                        latency = (datetime.now(timezone.utc) - event_dt).total_seconds() * 1000.0
                        result.latencies_ms.append(max(latency, 0.0))
                    except ValueError:
                        pass
    except Exception as exc:
        result.error = f"{type(exc).__name__}: {exc}"

    return result


async def _main_async(args) -> int:
    target = f"{args.url.rstrip('/')}?matchId={args.match_id}&since={args.since}"
    print(f"Connecting {args.clients} clients to {target} for up to {args.duration}s...")

    start = time.monotonic()
    tasks = [
        asyncio.create_task(
            _run_client(i, target, args.duration, args.min_balls)
        )
        for i in range(args.clients)
    ]
    results = await asyncio.gather(*tasks)
    elapsed = time.monotonic() - start

    connected = [r for r in results if r.connected]
    failed = [r for r in results if not r.connected or r.error is not None]
    total_messages = sum(len(r.seqs) for r in results)
    total_duplicates = sum(r.duplicates for r in results)
    total_out_of_order = sum(r.out_of_order for r in results)

    # Check sequence gaps inside each client's observed range.
    missing_gaps = 0
    all_latencies: list[float] = []
    for r in connected:
        all_latencies.extend(r.latencies_ms)
        if r.seqs:
            expected = set(range(min(r.seqs), max(r.seqs) + 1))
            missing_gaps += len(expected - set(r.seqs))

    all_latencies.sort()

    print("\n=== Krikbuzz Live WebSocket Load Test Report ===")
    print(f"Elapsed:           {elapsed:.2f}s")
    print(f"Clients connected: {len(connected)}/{args.clients}")
    print(f"Clients failed:    {len(failed)}")
    print(f"Total messages:    {total_messages}")
    print(f"Missing seq gaps:  {missing_gaps}")
    print(f"Duplicate seqs:    {total_duplicates}")
    print(f"Out-of-order seqs: {total_out_of_order}")
    if all_latencies:
        print(
            "Latency (ms):      "
            f"p50={_percentile(all_latencies, 50):.1f}  "
            f"p95={_percentile(all_latencies, 95):.1f}  "
            f"p99={_percentile(all_latencies, 99):.1f}  "
            f"max={all_latencies[-1]:.1f}"
        )
    else:
        print("Latency (ms):      n/a (no ball timestamps received)")

    if failed:
        print("\nSample errors:")
        for r in failed[:5]:
            print(f"  client {r.client_id}: {r.error}")

    if failed or missing_gaps or total_duplicates or total_out_of_order:
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="50-client native WebSocket load test.")
    parser.add_argument("--url", default="ws://localhost:8000/ws", help="WebSocket base URL.")
    parser.add_argument("--match-id", default="demo", help="Match ID to subscribe to.")
    parser.add_argument("--clients", type=int, default=50, help="Concurrent WebSocket clients.")
    parser.add_argument("--since", type=int, default=0, help="Initial replay sequence.")
    parser.add_argument("--duration", type=float, default=15.0, help="Seconds to stay connected.")
    parser.add_argument("--min-balls", type=int, default=None, help="Optional early exit after N balls per client.")
    args = parser.parse_args()
    return asyncio.run(_main_async(args))


if __name__ == "__main__":
    sys.exit(main())
