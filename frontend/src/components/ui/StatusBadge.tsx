import { Wifi, WifiOff } from "lucide-react";
import { formatMatchStatusLabel } from "@/lib/cricket";
import type { ConnectionState, MatchStatus } from "@/types/krikbuzz";

export function MatchStatusBadge({ status }: { status: MatchStatus }) {
  const isLive = status === "LIVE";
  const isBreak = status === "INNINGS_BREAK";

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded border px-2 py-0.5 text-[11px] font-semibold tracking-wider uppercase ${
        isLive
          ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
          : isBreak
            ? "border-amber-500/40 bg-amber-500/15 text-amber-300"
            : "border-zinc-700 bg-zinc-800/70 text-zinc-300"
      }`}
    >
      {isLive && (
        <span
          className="kb-live-dot h-1.5 w-1.5 rounded-full bg-emerald-400"
          aria-hidden="true"
        />
      )}
      {formatMatchStatusLabel(status)}
    </span>
  );
}

export function ConnectionBadge({ state }: { state: ConnectionState }) {
  const styles: Record<ConnectionState, string> = {
    live: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
    connecting: "border-zinc-700 bg-zinc-900 text-zinc-300",
    reconnecting: "border-amber-500/40 bg-amber-500/10 text-amber-300",
    offline: "border-rose-500/40 bg-rose-500/10 text-rose-300",
  };
  const labels: Record<ConnectionState, string> = {
    live: "Live Feed",
    connecting: "Connecting",
    reconnecting: "Reconnecting",
    offline: "Offline · REST Fallback",
  };

  return (
    <span
      role="status"
      aria-live="polite"
      className={`inline-flex items-center gap-1.5 rounded border px-2 py-0.5 text-[11px] font-medium ${styles[state]}`}
    >
      {state === "offline" ? (
        <WifiOff className="h-3 w-3" aria-hidden="true" />
      ) : (
        <Wifi className="h-3 w-3" aria-hidden="true" />
      )}
      <span>{labels[state]}</span>
    </span>
  );
}
