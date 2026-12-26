import type { BallRecord, MatchStatus } from "@/types/krikbuzz";

export function getTeamAbbr(team: string): string {
  const known: Record<string, string> = {
    India: "IND",
    Australia: "AUS",
    England: "ENG",
    "South Africa": "SA",
    "New Zealand": "NZ",
    Pakistan: "PAK",
    "Sri Lanka": "SL",
    "West Indies": "WI",
    Bangladesh: "BAN",
    Afghanistan: "AFG",
  };
  if (known[team]) return known[team];
  return team
    .split(/\s+/)
    .map((w) => w[0] ?? "")
    .join("")
    .toUpperCase()
    .slice(0, 3);
}

export function getBallChipLabel(ball: Pick<BallRecord, "isWicket" | "extraType" | "batterRuns" | "extraRuns" | "totalRuns">): string {
  if (ball.isWicket) return "W";
  if (ball.extraType === "WIDE") return ball.extraRuns > 1 ? `Wd+${ball.extraRuns - 1}` : "Wd";
  if (ball.extraType === "NO_BALL") return ball.batterRuns > 0 ? `Nb+${ball.batterRuns}` : "Nb";
  if (ball.extraType === "BYE") return `${ball.extraRuns}B`;
  if (ball.extraType === "LEG_BYE") return `${ball.extraRuns}Lb`;
  return String(ball.batterRuns);
}

export function getBallToneClass(ball: Pick<BallRecord, "isWicket" | "extraType" | "batterRuns">): string {
  if (ball.isWicket) {
    return "bg-rose-500/20 text-rose-300 border-rose-500/50";
  }
  if (ball.batterRuns === 6) {
    return "bg-emerald-500/25 text-emerald-300 border-emerald-400/60";
  }
  if (ball.batterRuns === 4) {
    return "bg-emerald-500/15 text-emerald-300 border-emerald-500/40";
  }
  if (ball.extraType) {
    return "bg-amber-500/15 text-amber-300 border-amber-500/40";
  }
  if (ball.batterRuns === 0) {
    return "bg-zinc-900 text-zinc-400 border-zinc-800";
  }
  return "bg-zinc-800/80 text-zinc-100 border-zinc-700";
}

export function getBallOutcomeDescription(ball: BallRecord): string {
  if (ball.isWicket) {
    const dismissal = (ball.dismissalType ?? "OUT").replace("_", " ").toLowerCase();
    return `Wicket · ${dismissal}`;
  }
  if (ball.extraType === "WIDE") return `Wide · ${ball.totalRuns} extra`;
  if (ball.extraType === "NO_BALL") return `No-ball · ${ball.totalRuns} runs`;
  if (ball.extraType === "BYE") return `Bye · ${ball.extraRuns}`;
  if (ball.extraType === "LEG_BYE") return `Leg bye · ${ball.extraRuns}`;
  if (ball.batterRuns === 6) return "Six";
  if (ball.batterRuns === 4) return "Four";
  if (ball.batterRuns === 0) return "Dot ball";
  return ball.batterRuns === 1 ? "1 run" : `${ball.batterRuns} runs`;
}

export function formatMatchStatusLabel(status: MatchStatus): string {
  switch (status) {
    case "LIVE":
      return "Live";
    case "INNINGS_BREAK":
      return "Innings Break";
    case "COMPLETED":
      return "Completed";
    case "UPCOMING":
      return "Upcoming";
  }
}

export function formatShortTime(iso: string): string {
  try {
    const d = new Date(iso);
    return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  } catch {
    return "";
  }
}

export function formatRate(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return value.toFixed(2);
}

export function parseCurrentOver(oversDisplay: string): number {
  const major = Number.parseInt(oversDisplay.split(".")[0] ?? "0", 10);
  return Number.isFinite(major) ? major + 1 : 1;
}
