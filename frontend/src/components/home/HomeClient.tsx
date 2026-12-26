"use client";

import { Activity, ArrowRight, Bot, MessageSquare, Radio, RefreshCw, Target } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { MatchCard } from "@/components/matches/MatchCard";
import { SkeletonBlock } from "@/components/ui/Skeleton";
import { MatchStatusBadge } from "@/components/ui/StatusBadge";
import { fetchMatchBalls, fetchMatches } from "@/lib/api";
import {
  formatRate,
  getBallChipLabel,
  getBallOutcomeDescription,
  getBallToneClass,
  getTeamAbbr,
} from "@/lib/cricket";
import type { BallRecord, MatchSummary } from "@/types/krikbuzz";

export function HomeClient() {
  const [matches, setMatches] = useState<MatchSummary[]>([]);
  const [recentBalls, setRecentBalls] = useState<BallRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (signal?: AbortSignal) => {
    setError(null);
    try {
      const list = await fetchMatches(signal);
      setMatches(list);
      const featured = list.find((m) => m.id === "demo") ?? list[0];
      if (featured) {
        const ballsRes = await fetchMatchBalls(featured.id, Math.max(0, featured.lastSeq - 8), signal);
        setRecentBalls(ballsRes.balls.slice(-8));
      } else {
        setRecentBalls([]);
      }
    } catch (err) {
      if ((err as Error).name === "AbortError") return;
      setError((err as Error).message || "Unable to connect to the live backend.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  const featured = matches.find((m) => m.id === "demo") ?? matches[0] ?? null;
  const otherMatches = featured ? matches.filter((m) => m.id !== featured.id) : [];

  return (
    <div className="mx-auto max-w-7xl space-y-10 px-4 py-8 sm:px-6 sm:py-10">
      {/* Hero / Featured Live Match */}
      <section className="grid gap-6 lg:grid-cols-[1.15fr_0.85fr] lg:items-center">
        <div className="space-y-5">
          <div className="inline-flex items-center gap-2 rounded border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-[11px] font-semibold tracking-wider text-emerald-300 uppercase">
            <Radio className="h-3.5 w-3.5" aria-hidden="true" />
            Real-Time Broadcast Match Centre
          </div>

          <h1 className="text-3xl font-bold tracking-tight text-white sm:text-4xl lg:text-5xl">
            Every ball, live.
            <br />
            <span className="text-emerald-400">Zero guesswork.</span>
          </h1>

          <p className="max-w-xl text-sm leading-relaxed text-[#9aa4af] sm:text-base">
            Follow ball-by-ball updates over native WebSockets, predict every over, climb the live leaderboard, chat with moderated fans, and ask grounded AI questions backed strictly by PostgreSQL match records.
          </p>

          <div className="flex flex-wrap items-center gap-3">
            <Link
              href={featured ? `/matches/${encodeURIComponent(featured.id)}` : "/matches/demo"}
              className="inline-flex h-10 items-center gap-2 rounded-md bg-emerald-600 px-5 text-sm font-semibold text-white transition-colors hover:bg-emerald-500"
            >
              Open Live Match Centre
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </Link>
            <Link
              href="/signup"
              className="inline-flex h-10 items-center rounded-md border border-[#2b3540] bg-[#101417] px-4 text-sm font-medium text-[#d3dbe3] transition-colors hover:border-[#3e4c5a] hover:text-white"
            >
              Join Fan Zone
            </Link>
          </div>
        </div>

        {/* Featured Match Card (real API data only) */}
        <div>
          {loading ? (
            <SkeletonBlock className="h-64 w-full rounded-lg" />
          ) : error ? (
            <div className="rounded-lg border border-amber-500/30 bg-[#101417] p-6">
              <p className="text-sm font-semibold text-white">Backend unreachable</p>
              <p className="mt-1 text-xs text-[#9aa4af]">{error}</p>
              <button
                type="button"
                onClick={() => {
                  setLoading(true);
                  void load();
                }}
                className="mt-4 inline-flex items-center gap-1.5 rounded-md border border-[#2b3540] bg-[#151a1f] px-3 py-1.5 text-xs font-medium text-white hover:border-emerald-500/40"
              >
                <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                Retry
              </button>
            </div>
          ) : !featured ? (
            <div className="rounded-lg border border-[#222930] bg-[#101417] p-6 text-center">
              <Activity className="mx-auto h-7 w-7 text-[#4c5864]" aria-hidden="true" />
              <p className="mt-3 text-sm font-semibold text-white">No matches available yet</p>
              <p className="mt-1 text-xs text-[#9aa4af]">
                Run <span className="font-mono text-[#d3dbe3]">manage.py seed_demo_match</span> on the backend to initialize the live demo match.
              </p>
            </div>
          ) : (
            <div className="overflow-hidden rounded-lg border border-[#263038] bg-[#101417]">
              <div className="flex items-center justify-between border-b border-[#1c2228] bg-[#0c0f12] px-4 py-2.5">
                <MatchStatusBadge status={featured.status} />
                <span className="font-mono text-xs text-[#7c8793]">
                  Featured · T{featured.oversLimit}
                </span>
              </div>

              <div className="p-5">
                <p className="text-xs font-medium text-[#9aa4af]">{featured.name}</p>
                <div className="mt-3 flex items-baseline justify-between gap-4">
                  <div>
                    <p className="text-[11px] font-semibold tracking-wider text-emerald-400 uppercase">
                      {getTeamAbbr(featured.battingTeam)} · Innings {featured.currentInnings}
                    </p>
                    <p className="mt-0.5 font-mono text-4xl font-bold tabular-nums text-white">
                      {featured.totalRuns}/{featured.totalWickets}
                    </p>
                  </div>
                  <div className="text-right">
                    <p className="font-mono text-base font-semibold tabular-nums text-[#d3dbe3]">
                      {featured.oversDisplay} ov
                    </p>
                    <p className="font-mono text-xs tabular-nums text-[#9aa4af]">
                      CRR {formatRate(featured.runRate)}
                    </p>
                  </div>
                </div>

                {featured.targetRuns !== null && featured.currentInnings === 2 && (
                  <p className="mt-2 font-mono text-xs text-amber-300">
                    Target {featured.targetRuns} · RRR {formatRate(featured.requiredRunRate)}
                  </p>
                )}

                <div className="mt-4 border-t border-[#1c2228] pt-3.5">
                  <p className="mb-2 text-[11px] font-medium tracking-wider text-[#7c8793] uppercase">
                    Recent deliveries
                  </p>
                  {recentBalls.length === 0 ? (
                    <p className="text-xs text-[#7c8793]">No deliveries yet.</p>
                  ) : (
                    <ul className="flex flex-wrap gap-1.5">
                      {recentBalls.map((ball) => (
                        <li key={ball.seq}>
                          <span
                            title={`${ball.overNumber}.${ball.ballNumber}: ${getBallOutcomeDescription(ball)}`}
                            className={`inline-flex h-7 min-w-7 items-center justify-center rounded border px-1.5 font-mono text-xs font-semibold tabular-nums ${getBallToneClass(ball)}`}
                          >
                            {getBallChipLabel(ball)}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                <Link
                  href={`/matches/${encodeURIComponent(featured.id)}`}
                  className="mt-5 flex h-9 w-full items-center justify-center gap-1.5 rounded-md border border-emerald-500/40 bg-emerald-500/10 text-xs font-semibold text-emerald-300 transition-colors hover:bg-emerald-500/20"
                >
                  Enter Match Centre
                  <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                </Link>
              </div>
            </div>
          )}
        </div>
      </section>

      {/* Capabilities Row */}
      <section className="grid gap-3 border-y border-[#1a2026] py-6 sm:grid-cols-3">
        <div className="flex items-start gap-3">
          <Target className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" aria-hidden="true" />
          <div>
            <h2 className="text-sm font-semibold text-white">Over Predictions</h2>
            <p className="mt-0.5 text-xs leading-relaxed text-[#8d98a4]">
              Pick 0–5, 6–10, or 11+ before the over begins. Server-locked and idempotently scored.
            </p>
          </div>
        </div>
        <div className="flex items-start gap-3">
          <MessageSquare className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" aria-hidden="true" />
          <div>
            <h2 className="text-sm font-semibold text-white">Moderated Fan Chat</h2>
            <p className="mt-0.5 text-xs leading-relaxed text-[#8d98a4]">
              Realtime WebSocket chat guarded by Redis Lua rate limits and Gemini moderation.
            </p>
          </div>
        </div>
        <div className="flex items-start gap-3">
          <Bot className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" aria-hidden="true" />
          <div>
            <h2 className="text-sm font-semibold text-white">Grounded AI Assistant</h2>
            <p className="mt-0.5 text-xs leading-relaxed text-[#8d98a4]">
              Ask about run rate, top scorers, or recent overs — strictly backed by live DB queries.
            </p>
          </div>
        </div>
      </section>

      {/* Other Matches (real API data only) */}
      <section className="space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-base font-semibold text-white">All Matches</h2>
          <span className="font-mono text-xs text-[#7c8793]">
            {matches.length} {matches.length === 1 ? "match" : "matches"}
          </span>
        </div>

        {loading ? (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <SkeletonBlock className="h-44 rounded-lg" />
            <SkeletonBlock className="h-44 rounded-lg" />
          </div>
        ) : matches.length === 0 ? (
          <p className="rounded-lg border border-[#222930] bg-[#101417] px-4 py-8 text-center text-sm text-[#8d98a4]">
            No matches are currently listed by the API.
          </p>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {featured && <MatchCard match={featured} />}
            {otherMatches.map((m) => (
              <MatchCard key={m.id} match={m} />
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
