"use client";

import { AlertCircle, CheckCircle2, Lock, Target } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { useAuth } from "@/components/providers/AuthProvider";
import { useToast } from "@/components/providers/ToastProvider";
import { ApiError, submitPrediction } from "@/lib/api";
import { parseCurrentOver } from "@/lib/cricket";
import type {
  BallRecord,
  MatchSummary,
  PredictionBucket,
  PredictionRecord,
} from "@/types/krikbuzz";

const BUCKETS: { value: PredictionBucket; label: string; hint: string }[] = [
  { value: "0-5", label: "0–5", hint: "Tight over" },
  { value: "6-10", label: "6–10", hint: "Balanced over" },
  { value: "11+", label: "11+", hint: "Big over" },
];

interface PredictionsPanelProps {
  match: MatchSummary;
  balls: BallRecord[];
}

export function PredictionsPanel({ match, balls }: PredictionsPanelProps) {
  const { user } = useAuth();
  const { pushToast } = useToast();

  const currentOver = useMemo(
    () => parseCurrentOver(match.oversDisplay),
    [match.oversDisplay]
  );
  const completedOvers = Math.max(currentOver - 1, 0);

  const defaultOver = useMemo(
    () => Math.min(currentOver + 1, match.oversLimit),
    [currentOver, match.oversLimit]
  );

  const [innings, setInnings] = useState<number>(match.currentInnings);
  const [targetOverText, setTargetOverText] = useState<string>(String(defaultOver));
  const [bucket, setBucket] = useState<PredictionBucket>("6-10");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [myPredictions, setMyPredictions] = useState<PredictionRecord[]>([]);

  const targetOver = useMemo(() => {
    const parsed = Number.parseInt(targetOverText, 10);
    return Number.isFinite(parsed) ? parsed : 0;
  }, [targetOverText]);

  const isTargetOverValid = targetOver >= 1 && targetOver <= match.oversLimit;

  useEffect(() => {
    if (innings < match.currentInnings) {
      setInnings(match.currentInnings);
      setTargetOverText(String(Math.min(currentOver + 1, match.oversLimit)));
    }
  }, [innings, match.currentInnings, currentOver, match.oversLimit]);

  // Match authoritative server locking rule (loop-safe: ignores old-loop balls).
  const isSelectedOverLocked = useMemo(() => {
    if (match.status === "COMPLETED") return true;
    if (innings < match.currentInnings) return true;
    if (innings > match.currentInnings) return false;
    if (!isTargetOverValid) return false;
    if (targetOver <= completedOvers) return true;
    if (targetOver > currentOver) return false;
    // Exact current over: locked only if the latest persisted ball belongs to it.
    const latestBall = balls[balls.length - 1];
    return Boolean(
      latestBall &&
        latestBall.innings === innings &&
        latestBall.overNumber === targetOver
    );
  }, [
    balls,
    completedOvers,
    currentOver,
    innings,
    isTargetOverValid,
    match.currentInnings,
    match.status,
    targetOver,
  ]);

  const alreadySubmittedForTarget = myPredictions.find(
    (p) => p.innings === innings && p.over === targetOver
  );

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!user || !isTargetOverValid || isSelectedOverLocked || alreadySubmittedForTarget) {
      return;
    }

    setSubmitting(true);
    setError(null);
    try {
      const created = await submitPrediction(match.id, {
        innings,
        over: targetOver,
        bucket,
      });
      setMyPredictions((prev) => [created, ...prev]);
      pushToast(`Locked prediction: Inn ${innings}, Over ${targetOver} (${bucket})`, "success");
    } catch (err) {
      const message =
        err instanceof ApiError ? err.message : "Could not submit prediction.";
      setError(message);
      pushToast(message, "error");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-white">Predict the Over</h3>
          <p className="text-xs text-[#7c8793]">
            Exact +10 pts · Adjacent +3 pts · Locks on first ball
          </p>
        </div>
        <Target className="h-4 w-4 shrink-0 text-emerald-400" aria-hidden="true" />
      </div>

      {!user ? (
        <div className="rounded-lg border border-[#222930] bg-[#0c0f12] p-4 text-sm">
          <p className="text-[#c5ced7]">
            Sign in to submit over predictions and climb the live leaderboard.
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            <Link
              href="/login"
              className="rounded-md bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500"
            >
              Log in
            </Link>
            <Link
              href="/signup"
              className="rounded-md border border-[#2b3540] bg-[#151a1f] px-3 py-1.5 text-xs font-medium text-[#d3dbe3] hover:text-white"
            >
              Create account
            </Link>
          </div>
        </div>
      ) : (
        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-3.5">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label
                htmlFor="pred-innings"
                className="mb-1 block text-[11px] font-medium tracking-wider text-[#9aa4af] uppercase"
              >
                Innings
              </label>
              <select
                id="pred-innings"
                value={innings}
                onChange={(e) => setInnings(Number(e.target.value))}
                className="h-9 w-full rounded-md border border-[#2a333d] bg-[#0c0f12] px-2.5 text-sm text-white focus:border-emerald-500 focus:outline-none"
              >
                <option value={1} disabled={match.currentInnings > 1}>
                  Innings 1
                </option>
                <option value={2}>Innings 2</option>
              </select>
            </div>
            <div>
              <label
                htmlFor="pred-over"
                className="mb-1 block text-[11px] font-medium tracking-wider text-[#9aa4af] uppercase"
              >
                Target Over
              </label>
              <input
                id="pred-over"
                type="text"
                inputMode="numeric"
                pattern="[0-9]*"
                maxLength={2}
                placeholder={String(defaultOver)}
                value={targetOverText}
                onChange={(e) => {
                  const cleaned = e.target.value.replace(/\D/g, "").replace(/^0+/, "");
                  setTargetOverText(cleaned);
                  setError(null);
                }}
                onBlur={() => {
                  if (!targetOverText) {
                    setTargetOverText(String(defaultOver));
                  } else if (targetOver > match.oversLimit) {
                    setTargetOverText(String(match.oversLimit));
                  }
                }}
                className="h-9 w-full rounded-md border border-[#2a333d] bg-[#0c0f12] px-2.5 font-mono text-sm text-white focus:border-emerald-500 focus:outline-none"
              />
            </div>
          </div>

          <fieldset>
            <legend className="mb-1.5 text-[11px] font-medium tracking-wider text-[#9aa4af] uppercase">
              Total runs in over {isTargetOverValid ? targetOver : "—"} (incl. extras)
            </legend>
            <div className="grid grid-cols-3 gap-2">
              {BUCKETS.map((opt) => {
                const selected = bucket === opt.value;
                return (
                  <button
                    key={opt.value}
                    type="button"
                    aria-pressed={selected}
                    disabled={!isTargetOverValid || isSelectedOverLocked || Boolean(alreadySubmittedForTarget) || submitting}
                    onClick={() => setBucket(opt.value)}
                    className={`flex flex-col items-center rounded-md border px-2 py-2.5 text-center transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${
                      selected
                        ? "border-emerald-500 bg-emerald-500/15 text-emerald-200"
                        : "border-[#2a333d] bg-[#0c0f12] text-[#d3dbe3] hover:border-[#3e4c5a]"
                    }`}
                  >
                    <span className="font-mono text-sm font-bold">{opt.label}</span>
                    <span className="mt-0.5 text-[10px] text-[#8d98a4]">{opt.hint}</span>
                  </button>
                );
              })}
            </div>
          </fieldset>

          {!isTargetOverValid && (
            <p className="rounded border border-amber-500/30 bg-amber-500/10 px-2.5 py-2 text-xs text-amber-200">
              Enter an over number between 1 and {match.oversLimit}.
            </p>
          )}

          {isTargetOverValid && isSelectedOverLocked && (
            <p className="flex items-center gap-1.5 rounded border border-amber-500/30 bg-amber-500/10 px-2.5 py-2 text-xs text-amber-200">
              <Lock className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              {match.status === "COMPLETED"
                ? "Match completed — predictions closed."
                : `Over ${targetOver} has already started and is locked.`}
            </p>
          )}

          {alreadySubmittedForTarget && (
            <p className="flex items-center gap-1.5 rounded border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-2 text-xs text-emerald-200">
              <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              Submitted: <strong className="font-mono">{alreadySubmittedForTarget.bucket}</strong>{" "}
              ({alreadySubmittedForTarget.status})
            </p>
          )}

          {error && (
            <p
              role="alert"
              className="flex items-start gap-1.5 rounded border border-rose-500/30 bg-rose-500/10 px-2.5 py-2 text-xs text-rose-200"
            >
              <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              <span>{error}</span>
            </p>
          )}

          <button
            type="submit"
            disabled={!isTargetOverValid || isSelectedOverLocked || Boolean(alreadySubmittedForTarget) || submitting}
            className="h-9 w-full rounded-md bg-emerald-600 text-sm font-semibold text-white transition-colors hover:bg-emerald-500 disabled:cursor-not-allowed disabled:bg-zinc-800 disabled:text-zinc-500"
          >
            {submitting ? "Submitting…" : "Lock Prediction"}
          </button>
        </form>
      )}

      {myPredictions.length > 0 && (
        <div className="border-t border-[#1c2228] pt-3">
          <h4 className="mb-2 text-[11px] font-medium tracking-wider text-[#7c8793] uppercase">
            Submitted this session
          </h4>
          <ul className="space-y-1.5">
            {myPredictions.map((pred) => (
              <li
                key={pred.id}
                className="flex items-center justify-between rounded border border-[#222930] bg-[#0c0f12] px-3 py-2 text-xs"
              >
                <span className="text-[#c5ced7]">
                  Inn {pred.innings} · Over {pred.over}{" "}
                  <span className="ml-1 font-mono font-semibold text-white">
                    {pred.bucket}
                  </span>
                </span>
                <span className="font-mono text-[11px] text-[#9aa4af]">
                  {pred.points !== null ? `${pred.points} pts` : pred.status}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
