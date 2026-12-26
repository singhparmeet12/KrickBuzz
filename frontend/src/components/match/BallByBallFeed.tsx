"use client";

import { AnimatePresence, motion } from "framer-motion";
import { Activity, Bot, FileText } from "lucide-react";
import {
  formatShortTime,
  getBallChipLabel,
  getBallOutcomeDescription,
  getBallToneClass,
} from "@/lib/cricket";
import type { BallRecord } from "@/types/krikbuzz";

interface BallByBallFeedProps {
  balls: BallRecord[];
  maxHeightClass?: string;
}

export function BallByBallFeed({
  balls,
  maxHeightClass = "max-h-[640px]",
}: BallByBallFeedProps) {
  const ordered = [...balls].reverse();

  if (ordered.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center rounded-lg border border-[#222930] bg-[#101417] px-6 py-14 text-center">
        <Activity className="h-7 w-7 text-[#4c5864]" aria-hidden="true" />
        <p className="mt-3 text-sm font-medium text-[#d3dbe3]">
          No deliveries recorded yet
        </p>
        <p className="mt-1 max-w-sm text-xs text-[#7c8793]">
          Deliveries will stream in automatically as soon as the simulator or admin triggers the next ball.
        </p>
      </div>
    );
  }

  return (
    <section
      aria-label="Ball-by-ball commentary"
      className="rounded-lg border border-[#222930] bg-[#101417]"
    >
      <div className="flex items-center justify-between border-b border-[#1c2228] px-4 py-3">
        <h2 className="text-sm font-semibold text-white">Ball-by-Ball &amp; Commentary</h2>
        <span className="font-mono text-xs text-[#7c8793]">
          {balls.length} {balls.length === 1 ? "delivery" : "deliveries"}
        </span>
      </div>

      <ol
        className={`kb-scroll divide-y divide-[#1a2026] overflow-y-auto ${maxHeightClass}`}
      >
        <AnimatePresence initial={false}>
          {ordered.map((ball) => (
            <motion.li
              key={ball.seq}
              initial={{ opacity: 0, y: -6 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.16 }}
              className={`px-4 py-3.5 ${
                ball.isWicket
                  ? "bg-rose-950/15"
                  : ball.batterRuns === 6 || ball.batterRuns === 4
                    ? "bg-emerald-950/10"
                    : ""
              }`}
            >
              <div className="flex items-start gap-3">
                <div className="flex w-12 shrink-0 flex-col items-center gap-1 pt-0.5">
                  <span className="font-mono text-xs font-semibold tabular-nums text-[#c5ced7]">
                    {ball.overNumber}.{ball.ballNumber}
                  </span>
                  <span
                    className={`inline-flex h-7 min-w-8 items-center justify-center rounded border px-1.5 font-mono text-xs font-bold tabular-nums ${getBallToneClass(ball)}`}
                  >
                    {getBallChipLabel(ball)}
                  </span>
                </div>

                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="text-xs font-medium text-[#d3dbe3]">
                      <span className="text-white">{ball.bowler}</span> to{" "}
                      <span className="text-white">{ball.striker}</span>
                      <span className="mx-1.5 text-[#505b66]">·</span>
                      <span
                        className={
                          ball.isWicket
                            ? "font-semibold text-rose-300"
                            : ball.batterRuns >= 4
                              ? "font-semibold text-emerald-300"
                              : ball.extraType
                                ? "font-medium text-amber-300"
                                : "text-[#9aa4af]"
                        }
                      >
                        {getBallOutcomeDescription(ball)}
                      </span>
                    </p>
                    <span className="font-mono text-[11px] tabular-nums text-[#67727e]">
                      Inn {ball.innings} · {formatShortTime(ball.createdAt)}
                    </span>
                  </div>

                  {/* Display ONLY persisted GENERATED or FALLBACK commentary */}
                  {ball.commentary ? (
                    <div className="mt-2 flex flex-wrap items-start gap-2 text-sm leading-relaxed text-[#cfd7df]">
                      <span
                        className={`mt-0.5 inline-flex shrink-0 items-center gap-1 rounded border px-1.5 py-0.5 text-[10px] font-semibold tracking-wider uppercase ${
                          ball.commentary.source === "ai"
                            ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                            : "border-zinc-700 bg-zinc-800/70 text-zinc-300"
                        }`}
                      >
                        {ball.commentary.source === "ai" ? (
                          <Bot className="h-3 w-3" aria-hidden="true" />
                        ) : (
                          <FileText className="h-3 w-3" aria-hidden="true" />
                        )}
                        {ball.commentary.source === "ai" ? "AI" : "Fallback"}
                      </span>
                      <span className="min-w-0 flex-1">{ball.commentary.text}</span>
                    </div>
                  ) : (
                    <p className="mt-1.5 text-xs text-[#6e7985]">
                      Commentary pending generation…
                    </p>
                  )}
                </div>
              </div>
            </motion.li>
          ))}
        </AnimatePresence>
      </ol>
    </section>
  );
}
