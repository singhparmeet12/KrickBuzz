"use client";

import { Trophy } from "lucide-react";
import { useAuth } from "@/components/providers/AuthProvider";
import type { LeaderboardEntry } from "@/types/krikbuzz";

export function LeaderboardPanel({ rankings }: { rankings: LeaderboardEntry[] }) {
  const { user } = useAuth();

  if (rankings.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center rounded-lg border border-[#222930] bg-[#0c0f12] px-4 py-10 text-center">
        <Trophy className="h-6 w-6 text-[#4c5864]" aria-hidden="true" />
        <p className="mt-2.5 text-sm font-medium text-[#d3dbe3]">
          No scored predictions yet
        </p>
        <p className="mt-1 text-xs text-[#7c8793]">
          Rankings update automatically after each completed over.
        </p>
      </div>
    );
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-xs">
        <thead>
          <tr className="border-b border-[#1c2228] text-[11px] font-medium tracking-wider text-[#7c8793] uppercase">
            <th className="py-2 pr-2">#</th>
            <th className="py-2 pr-2">Fan</th>
            <th className="py-2 pr-2 text-right">Pts</th>
            <th className="py-2 text-right">Hits</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-[#181e24]">
          {rankings.map((row) => {
            const isCurrentUser = user?.id === row.userId;
            return (
              <tr
                key={row.userId}
                className={
                  isCurrentUser
                    ? "bg-emerald-500/10 text-white"
                    : "text-[#cfd7df]"
                }
              >
                <td className="py-2.5 pr-2 font-mono font-semibold tabular-nums text-[#9aa4af]">
                  {row.rank}
                </td>
                <td className="max-w-[140px] truncate py-2.5 pr-2 font-medium text-white">
                  {row.name}
                  {isCurrentUser && (
                    <span className="ml-1.5 rounded bg-emerald-500/20 px-1 py-0.5 text-[10px] font-semibold text-emerald-300">
                      You
                    </span>
                  )}
                </td>
                <td className="py-2.5 pr-2 text-right font-mono font-bold tabular-nums text-emerald-300">
                  {row.totalPoints}
                </td>
                <td className="py-2.5 text-right font-mono tabular-nums text-[#9aa4af]">
                  {row.correctPredictions}/{row.totalPredictions}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
