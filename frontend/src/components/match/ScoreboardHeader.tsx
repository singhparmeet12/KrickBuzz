"use client";

import { motion } from "framer-motion";
import { Shield, Target, Trophy } from "lucide-react";
import { ConnectionBadge, MatchStatusBadge } from "@/components/ui/StatusBadge";
import {
  formatRate,
  getBallChipLabel,
  getBallOutcomeDescription,
  getBallToneClass,
  getTeamAbbr,
} from "@/lib/cricket";
import type { BallRecord, ConnectionState, MatchSummary } from "@/types/krikbuzz";

interface ScoreboardHeaderProps {
  match: MatchSummary;
  recentBalls: BallRecord[];
  connectionState: ConnectionState;
  lastSeq: number;
}

export function ScoreboardHeader({
  match,
  recentBalls,
  connectionState,
  lastSeq,
}: ScoreboardHeaderProps) {
  const latestBall = recentBalls[recentBalls.length - 1];
  const striker = match.currentStriker || latestBall?.striker || "—";
  const nonStriker = match.currentNonStriker || latestBall?.nonStriker || "—";
  const bowler = match.currentBowler || latestBall?.bowler || "—";
  const runsNeeded =
    match.currentInnings === 2 && match.targetRuns !== null
      ? Math.max(match.targetRuns - match.totalRuns, 0)
      : null;

  return (
    <section
      aria-label="Live scoreboard"
      className="overflow-hidden rounded-lg border border-[#222930] bg-[#101417]"
    >
      {/* Top Broadcast Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#1c2228] bg-[#0c0f12] px-4 py-2.5 sm:px-5">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <MatchStatusBadge status={match.status} />
          <span className="truncate text-xs font-medium text-[#d3dbe3]">
            {match.name}
          </span>
          <span className="font-mono text-[11px] text-[#7c8793]">
            T{match.oversLimit} · Innings {match.currentInnings}
          </span>
        </div>
        <div className="flex items-center gap-2">
          <ConnectionBadge state={connectionState} />
          <span
            className="hidden font-mono text-[11px] text-[#7c8793] sm:inline"
            title="Highest processed delivery sequence number"
          >
            SEQ #{lastSeq}
          </span>
        </div>
      </div>

      {/* Main Score Row */}
      <div className="grid gap-5 p-4 sm:p-5 lg:grid-cols-[1fr_auto] lg:items-center">
        <div className="min-w-0">
          <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
            <span className="rounded border border-[#2b3540] bg-[#151a1f] px-2 py-0.5 font-mono text-xs font-bold tracking-wider text-white">
              {getTeamAbbr(match.battingTeam)}
            </span>
            <h1 className="text-lg font-semibold text-white sm:text-xl">
              {match.battingTeam}
              <span className="mx-2 text-sm font-normal text-[#7c8793]">vs</span>
              <span className="text-[#c5ced7]">{match.bowlingTeam}</span>
            </h1>
          </div>

          <div className="mt-3 flex flex-wrap items-baseline gap-x-4 gap-y-1">
            <motion.p
              key={`${match.totalRuns}-${match.totalWickets}`}
              initial={{ opacity: 0.7, y: -3 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.18 }}
              aria-live="polite"
              className="font-mono text-4xl font-bold tracking-tight tabular-nums text-white sm:text-5xl"
            >
              {match.totalRuns}/{match.totalWickets}
            </motion.p>
            <p className="font-mono text-lg tabular-nums text-[#9aa4af]">
              ({match.oversDisplay}{" "}
              <span className="text-sm text-[#7c8793]">/ {match.oversLimit} ov</span>)
            </p>
          </div>

          {match.status === "COMPLETED" && match.resultSummary ? (
            <p className="mt-2.5 inline-flex items-center gap-1.5 rounded border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-xs font-medium text-emerald-300">
              <Trophy className="h-3.5 w-3.5" aria-hidden="true" />
              {match.resultSummary}
            </p>
          ) : match.currentInnings === 2 && match.targetRuns !== null ? (
            <p className="mt-2.5 inline-flex items-center gap-1.5 text-xs text-[#c5ced7]">
              <Target className="h-3.5 w-3.5 text-amber-400" aria-hidden="true" />
              Target <span className="font-mono font-semibold text-white">{match.targetRuns}</span>
              {runsNeeded !== null && (
                <span>
                  · Need <span className="font-mono font-semibold text-white">{runsNeeded}</span>
                  {typeof match.remainingBalls === "number" && (
                    <span> in {match.remainingBalls} balls</span>
                  )}
                </span>
              )}
            </p>
          ) : null}
        </div>

        {/* Stat Strip */}
        <dl className="grid grid-cols-2 gap-x-6 gap-y-3 border-t border-[#1c2228] pt-4 sm:grid-cols-4 lg:border-t-0 lg:border-l lg:pt-0 lg:pl-6">
          <div>
            <dt className="text-[11px] font-medium tracking-wider text-[#7c8793] uppercase">
              CRR
            </dt>
            <dd className="mt-0.5 font-mono text-lg font-semibold tabular-nums text-white">
              {formatRate(match.runRate)}
            </dd>
          </div>
          <div>
            <dt className="text-[11px] font-medium tracking-wider text-[#7c8793] uppercase">
              RRR
            </dt>
            <dd className="mt-0.5 font-mono text-lg font-semibold tabular-nums text-white">
              {formatRate(match.requiredRunRate)}
            </dd>
          </div>
          <div>
            <dt className="text-[11px] font-medium tracking-wider text-[#7c8793] uppercase">
              Target
            </dt>
            <dd className="mt-0.5 font-mono text-lg font-semibold tabular-nums text-white">
              {match.targetRuns ?? "—"}
            </dd>
          </div>
          <div>
            <dt className="text-[11px] font-medium tracking-wider text-[#7c8793] uppercase">
              Innings
            </dt>
            <dd className="mt-0.5 font-mono text-lg font-semibold tabular-nums text-white">
              {match.currentInnings}/2
            </dd>
          </div>
        </dl>
      </div>

      {/* Crease & Recent Deliveries */}
      <div className="flex flex-col gap-3 border-t border-[#1c2228] bg-[#0c0f12] px-4 py-3 sm:px-5 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5 text-xs text-[#9aa4af]">
          <span className="inline-flex items-center gap-1.5">
            <Shield className="h-3.5 w-3.5 text-emerald-400" aria-hidden="true" />
            <span>
              Striker: <strong className="font-medium text-white">{striker}</strong>
            </span>
          </span>
          <span>
            Non-striker: <strong className="font-medium text-[#d3dbe3]">{nonStriker}</strong>
          </span>
          <span>
            Bowler: <strong className="font-medium text-[#d3dbe3]">{bowler}</strong>
          </span>
        </div>

        <div className="kb-tablist flex items-center gap-2 overflow-x-auto">
          <span className="shrink-0 text-[11px] font-medium tracking-wider text-[#7c8793] uppercase">
            Recent
          </span>
          {recentBalls.length === 0 ? (
            <span className="text-xs text-[#7c8793]">Waiting for first ball…</span>
          ) : (
            <ul className="flex items-center gap-1.5" aria-label="Recent deliveries">
              {recentBalls.slice(-8).map((ball, idx, arr) => (
                <li
                  key={ball.seq}
                  className={idx < arr.length - 6 ? "hidden shrink-0 sm:block" : "shrink-0"}
                >
                  <span
                    title={`Over ${ball.overNumber}.${ball.ballNumber}: ${getBallOutcomeDescription(ball)}`}
                    className={`inline-flex h-7 min-w-7 items-center justify-center rounded border px-1.5 font-mono text-xs font-semibold tabular-nums ${getBallToneClass(ball)}`}
                  >
                    {getBallChipLabel(ball)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </section>
  );
}
