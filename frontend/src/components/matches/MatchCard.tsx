import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { MatchStatusBadge } from "@/components/ui/StatusBadge";
import { formatRate, getTeamAbbr } from "@/lib/cricket";
import type { MatchSummary } from "@/types/krikbuzz";

export function MatchCard({ match }: { match: MatchSummary }) {
  return (
    <Link
      href={`/matches/${encodeURIComponent(match.id)}`}
      className="group flex flex-col justify-between rounded-lg border border-[#222930] bg-[#101417] p-4 transition-colors hover:border-emerald-500/40 hover:bg-[#13181c]"
    >
      <div>
        <div className="mb-3 flex items-center justify-between gap-2">
          <MatchStatusBadge status={match.status} />
          <span className="font-mono text-xs text-[#7c8793]">
            T{match.oversLimit} · Inn {match.currentInnings}
          </span>
        </div>

        <h3 className="text-sm font-semibold text-white">{match.name}</h3>

        <div className="mt-4 flex items-baseline justify-between gap-4 border-y border-[#1b2127] py-3">
          <div>
            <p className="text-xs font-medium tracking-wider text-[#9aa4af] uppercase">
              {getTeamAbbr(match.battingTeam)} · Batting
            </p>
            <p className="mt-0.5 font-mono text-2xl font-bold tabular-nums text-white">
              {match.totalRuns}/{match.totalWickets}
            </p>
          </div>
          <div className="text-right">
            <p className="font-mono text-sm font-semibold tabular-nums text-[#d3dbe3]">
              {match.oversDisplay} <span className="text-xs font-normal text-[#7c8793]">ov</span>
            </p>
            <p className="font-mono text-xs tabular-nums text-[#9aa4af]">
              CRR {formatRate(match.runRate)}
            </p>
          </div>
        </div>
      </div>

      <div className="mt-3 flex items-center justify-between text-xs">
        <span className="text-[#9aa4af]">
          {match.resultSummary
            ? match.resultSummary
            : match.targetRuns
              ? `Target ${match.targetRuns}`
              : `vs ${match.bowlingTeam}`}
        </span>
        <span className="inline-flex items-center gap-1 font-medium text-emerald-400 transition-transform group-hover:translate-x-0.5">
          Open
          <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
        </span>
      </div>
    </Link>
  );
}
