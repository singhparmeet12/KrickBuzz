"use client";

import { Loader2, WifiOff } from "lucide-react";
import { useEffect, useState } from "react";

export function SkeletonBlock({ className = "" }: { className?: string }) {
  return (
    <div
      aria-hidden="true"
      className={`animate-pulse rounded bg-[#151a1f] ${className}`}
    />
  );
}

/**
 * Progressive, calm loading message for slow mobile links or Render Free cold starts.
 * Appears only if loading lasts longer than 3s so fast loads stay visually minimal.
 */
export function SlowLoadNotice({ label = "Loading live match data…" }: { label?: string }) {
  const [stage, setStage] = useState<0 | 1 | 2>(0);

  useEffect(() => {
    const t1 = window.setTimeout(() => setStage(1), 3000);
    const t2 = window.setTimeout(() => setStage(2), 9500);
    return () => {
      window.clearTimeout(t1);
      window.clearTimeout(t2);
    };
  }, []);

  if (stage === 0) return null;

  return (
    <div
      role="status"
      aria-live="polite"
      className="flex items-center gap-2.5 rounded-md border border-[#222930] bg-[#0e1317] px-3.5 py-2.5 text-xs text-[#9aa4af]"
    >
      <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-emerald-400 motion-reduce:animate-none" aria-hidden="true" />
      <span>
        {stage === 1
          ? label
          : "Waking up the live server (free hosting can take ~20–40s on first visit). Thanks for your patience."}
      </span>
    </div>
  );
}

/** Lightweight inline notice shown when the browser reports no internet connection. */
export function OfflineBanner() {
  const [offline, setOffline] = useState(false);

  useEffect(() => {
    setOffline(!navigator.onLine);
    const onOffline = () => setOffline(true);
    const onOnline = () => setOffline(false);
    window.addEventListener("offline", onOffline);
    window.addEventListener("online", onOnline);
    return () => {
      window.removeEventListener("offline", onOffline);
      window.removeEventListener("online", onOnline);
    };
  }, []);

  if (!offline) return null;

  return (
    <div
      role="alert"
      className="flex items-center gap-2 rounded-md border border-amber-500/35 bg-amber-500/10 px-3.5 py-2 text-xs text-amber-200"
    >
      <WifiOff className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span>You appear to be offline. Live updates will resume automatically when you reconnect.</span>
    </div>
  );
}
