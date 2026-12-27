"use client";

import { motion, useReducedMotion } from "framer-motion";
import { Activity, ArrowRight, Bot, MessageSquare, Radio, RefreshCw, Target } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { MatchCard } from "@/components/matches/MatchCard";
import { OfflineBanner, SkeletonBlock, SlowLoadNotice } from "@/components/ui/Skeleton";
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
  const prefersReducedMotion = useReducedMotion();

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
    <div>
      {/* Atmospheric Full-Bleed Hero Stage with 3D Cricket Visual */}
      <section className="relative overflow-hidden border-b border-[#161c22] bg-[#06080a]">
        {/* Subtle emerald stadium ambient light */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -top-24 right-0 h-[420px] w-[520px] rounded-full bg-emerald-600/10 blur-[110px]"
        />

        <div className="relative mx-auto max-w-7xl px-4 pt-8 pb-6 sm:px-6 sm:pt-10 lg:pt-8 lg:pb-8">
          <div className="grid items-center gap-6 lg:grid-cols-[0.92fr_1.08fr] lg:gap-4">
            {/* Hero Copy */}
            <motion.div
              initial={prefersReducedMotion ? false : { opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.45, ease: "easeOut" }}
              className="relative z-10 space-y-5 lg:py-6"
            >
              <div className="inline-flex items-center gap-2 rounded border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-[11px] font-semibold tracking-wider text-emerald-300 uppercase">
                <Radio className="h-3.5 w-3.5" aria-hidden="true" />
                Real-Time Broadcast Match Centre
              </div>

              <h1 className="text-3xl font-bold tracking-tight text-white sm:text-4xl lg:text-[3.25rem] lg:leading-[1.08]">
                Every ball, live.
                <br />
                <span className="text-emerald-400">Zero guesswork.</span>
              </h1>

              <p className="max-w-lg text-sm leading-relaxed text-[#9aa4af] sm:text-base">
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
                  className="inline-flex h-10 items-center rounded-md border border-[#2b3540] bg-[#101417]/90 px-4 text-sm font-medium text-[#d3dbe3] transition-colors hover:border-[#3e4c5a] hover:text-white"
                >
                  Join Fan Zone
                </Link>
              </div>
            </motion.div>

            {/* 3D Cricket Broadcast Visual (seamlessly edge-blended on desktop & mobile) */}
            <motion.div
              initial={prefersReducedMotion ? false : { opacity: 0, scale: 0.98 }}
              animate={{ opacity: 1, scale: 1 }}
              transition={{ duration: 0.55, ease: "easeOut" }}
              className="relative -mx-4 sm:mx-0 lg:-mr-6"
            >
              <div className="relative aspect-[16/10] w-full overflow-hidden sm:aspect-[16/9] lg:min-h-[360px]">
                <Image
                  src="/images/hero-cricket-3d.jpg"
                  alt="3D cricket diorama showing a glossy crimson leather ball flying past wooden stumps and bails over an emerald turf pitch inside a dark floodlit stadium"
                  fill
                  priority
                  fetchPriority="high"
                  quality={78}
                  sizes="(max-width: 1023px) 100vw, 56vw"
                  className="object-cover object-[76%_46%] scale-[1.08] sm:scale-100 sm:object-[72%_46%] lg:object-[74%_45%]"
                />
                {/* Seamless vignette masks merging the render into #06080a on all edges */}
                <div
                  aria-hidden="true"
                  className="pointer-events-none absolute inset-y-0 left-0 w-1/3 bg-gradient-to-r from-[#06080a] via-[#06080a]/65 to-transparent"
                />
                <div
                  aria-hidden="true"
                  className="pointer-events-none absolute inset-y-0 right-0 w-16 bg-gradient-to-l from-[#06080a] to-transparent"
                />
                <div
                  aria-hidden="true"
                  className="pointer-events-none absolute inset-x-0 top-0 h-12 bg-gradient-to-b from-[#06080a] to-transparent"
                />
                <div
                  aria-hidden="true"
                  className="pointer-events-none absolute inset-x-0 bottom-0 h-16 bg-gradient-to-t from-[#06080a] via-[#06080a]/60 to-transparent"
                />
              </div>
            </motion.div>
          </div>

          {/* Featured Live Match Broadcast Strip (real API data only) */}
          <div className="relative z-10 mt-4 space-y-2.5 lg:-mt-2">
            <OfflineBanner />
            {loading ? (
              <div className="space-y-2.5">
                <SkeletonBlock className="h-32 w-full rounded-lg lg:h-28" />
                <SlowLoadNotice label="Fetching live match scorecards…" />
              </div>
            ) : error ? (
              <div className="flex flex-col gap-3 rounded-lg border border-amber-500/30 bg-[#101417]/95 p-5 backdrop-blur-sm sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <p className="text-sm font-semibold text-white">Backend unreachable</p>
                  <p className="mt-0.5 text-xs text-[#9aa4af]">{error}</p>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setLoading(true);
                    void load();
                  }}
                  className="inline-flex h-9 shrink-0 items-center justify-center gap-1.5 rounded-md border border-[#2b3540] bg-[#151a1f] px-4 text-xs font-medium text-white hover:border-emerald-500/40"
                >
                  <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                  Retry
                </button>
              </div>
            ) : !featured ? (
              <div className="rounded-lg border border-[#222930] bg-[#101417]/95 p-6 text-center backdrop-blur-sm">
                <Activity className="mx-auto h-7 w-7 text-[#4c5864]" aria-hidden="true" />
                <p className="mt-3 text-sm font-semibold text-white">No matches available yet</p>
                <p className="mt-1 text-xs text-[#9aa4af]">
                  Run <span className="font-mono text-[#d3dbe3]">manage.py seed_demo_match</span> on the backend to initialize the live demo match.
                </p>
              </div>
            ) : (
              <div className="overflow-hidden rounded-lg border border-[#263038] bg-[#0e1317]/92 shadow-[0_12px_40px_rgba(0,0,0,0.45)] backdrop-blur-md">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#1c2228] bg-[#0b0f12]/90 px-4 py-2">
                  <div className="flex items-center gap-3">
                    <MatchStatusBadge status={featured.status} />
                    <span className="text-xs font-medium text-[#c2cbd4]">{featured.name}</span>
                  </div>
                  <span className="font-mono text-xs text-[#7c8793]">
                    Featured · T{featured.oversLimit}
                  </span>
                </div>

                <div className="grid gap-5 p-4 sm:p-5 lg:grid-cols-[auto_1fr_auto] lg:items-center lg:gap-8">
                  {/* Live Score */}
                  <div className="flex items-baseline justify-between gap-6 lg:justify-start">
                    <div>
                      <p className="text-[11px] font-semibold tracking-wider text-emerald-400 uppercase">
                        {getTeamAbbr(featured.battingTeam)} · Innings {featured.currentInnings}
                      </p>
                      <p className="mt-0.5 font-mono text-4xl font-bold tabular-nums text-white">
                        {featured.totalRuns}/{featured.totalWickets}
                      </p>
                    </div>
                    <div className="text-right lg:text-left">
                      <p className="font-mono text-base font-semibold tabular-nums text-[#d3dbe3]">
                        {featured.oversDisplay} ov
                      </p>
                      <p className="font-mono text-xs tabular-nums text-[#9aa4af]">
                        CRR {formatRate(featured.runRate)}
                      </p>
                      {featured.targetRuns !== null && featured.currentInnings === 2 && (
                        <p className="mt-0.5 font-mono text-xs text-amber-300">
                          Target {featured.targetRuns} · RRR {formatRate(featured.requiredRunRate)}
                        </p>
                      )}
                    </div>
                  </div>

                  {/* Recent Deliveries */}
                  <div className="border-t border-[#1c2228] pt-3.5 lg:border-t-0 lg:border-l lg:pt-0 lg:pl-7">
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

                  {/* Enter Match CTA */}
                  <Link
                    href={`/matches/${encodeURIComponent(featured.id)}`}
                    className="flex h-10 w-full items-center justify-center gap-1.5 rounded-md border border-emerald-500/40 bg-emerald-500/10 px-5 text-xs font-semibold text-emerald-300 transition-colors hover:bg-emerald-500/20 lg:w-auto lg:shrink-0"
                  >
                    Enter Match Centre
                    <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                  </Link>
                </div>
              </div>
            )}
          </div>
        </div>
      </section>

      <div className="mx-auto max-w-7xl space-y-10 px-4 py-8 sm:px-6 sm:py-10">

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
    </div>
  );
}
