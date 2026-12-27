"use client";

import { AlertCircle, ArrowLeft, Bot, MessageSquare, RefreshCw, Target, Trophy, Activity } from "lucide-react";
import Link from "next/link";
import { useRef, useState, type KeyboardEvent } from "react";
import { OfflineBanner, SkeletonBlock, SlowLoadNotice } from "@/components/ui/Skeleton";
import { useMatchLive } from "@/hooks/useMatchLive";
import { AskMatchPanel } from "./AskMatchPanel";
import { BallByBallFeed } from "./BallByBallFeed";
import { ChatPanel } from "./ChatPanel";
import { LeaderboardPanel } from "./LeaderboardPanel";
import { PredictionsPanel } from "./PredictionsPanel";
import { ScoreboardHeader } from "./ScoreboardHeader";

type SideTab = "predictions" | "leaderboard" | "chat" | "ask";
type MobileTab = "commentary" | SideTab;

const SIDE_TABS: { id: SideTab; label: string; icon: typeof Target }[] = [
  { id: "predictions", label: "Predict", icon: Target },
  { id: "leaderboard", label: "Leaders", icon: Trophy },
  { id: "chat", label: "Chat", icon: MessageSquare },
  { id: "ask", label: "Ask AI", icon: Bot },
];

const MOBILE_TABS: { id: MobileTab; label: string; icon: typeof Target }[] = [
  { id: "commentary", label: "Balls", icon: Activity },
  ...SIDE_TABS,
];

export function MatchCentreClient({ matchId }: { matchId: string }) {
  const {
    match,
    balls,
    rankings,
    messages,
    connectionState,
    lastSeq,
    loading,
    notFound,
    error,
    refreshAll,
    appendLocalMessage,
  } = useMatchLive(matchId);

  const [sideTab, setSideTab] = useState<SideTab>("predictions");
  const [mobileTab, setMobileTab] = useState<MobileTab>("commentary");
  const desktopTabRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const mobileTabRefs = useRef<(HTMLButtonElement | null)[]>([]);

  const handleDesktopKeyDown = (e: KeyboardEvent, idx: number) => {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    e.preventDefault();
    const nextIdx =
      e.key === "ArrowRight"
        ? (idx + 1) % SIDE_TABS.length
        : (idx - 1 + SIDE_TABS.length) % SIDE_TABS.length;
    setSideTab(SIDE_TABS[nextIdx].id);
    desktopTabRefs.current[nextIdx]?.focus();
  };

  const handleMobileKeyDown = (e: KeyboardEvent, idx: number) => {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    e.preventDefault();
    const nextIdx =
      e.key === "ArrowRight"
        ? (idx + 1) % MOBILE_TABS.length
        : (idx - 1 + MOBILE_TABS.length) % MOBILE_TABS.length;
    setMobileTab(MOBILE_TABS[nextIdx].id);
    mobileTabRefs.current[nextIdx]?.focus();
  };

  if (loading) {
    return (
      <div className="mx-auto max-w-7xl space-y-4 px-4 py-6 sm:px-6">
        <OfflineBanner />
        <SlowLoadNotice label="Syncing live scoreboard and recent deliveries…" />
        <SkeletonBlock className="h-44 w-full rounded-lg" />
        <div className="grid gap-4 lg:grid-cols-[1fr_380px]">
          <SkeletonBlock className="h-[460px] w-full rounded-lg" />
          <SkeletonBlock className="h-[460px] w-full rounded-lg" />
        </div>
      </div>
    );
  }

  if (notFound) {
    return (
      <div className="mx-auto max-w-xl px-4 py-20 text-center">
        <h1 className="text-xl font-bold text-white">Match not found</h1>
        <p className="mt-2 text-sm text-[#9aa4af]">
          No match exists with ID <span className="font-mono text-white">{matchId}</span>.
        </p>
        <Link
          href="/"
          className="mt-6 inline-flex items-center gap-1.5 rounded-md bg-emerald-600 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-500"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to matches
        </Link>
      </div>
    );
  }

  if (error && !match) {
    return (
      <div className="mx-auto max-w-xl px-4 py-20 text-center">
        <AlertCircle className="mx-auto h-8 w-8 text-amber-400" aria-hidden="true" />
        <h1 className="mt-3 text-lg font-bold text-white">Unable to connect to match centre</h1>
        <p className="mt-1.5 text-sm text-[#9aa4af]">{error}</p>
        <button
          type="button"
          onClick={() => void refreshAll()}
          className="mt-6 inline-flex items-center gap-1.5 rounded-md border border-[#2b3540] bg-[#101417] px-4 py-2 text-sm font-medium text-white hover:border-emerald-500/40"
        >
          <RefreshCw className="h-4 w-4" aria-hidden="true" />
          Retry
        </button>
      </div>
    );
  }

  if (!match) return null;

  return (
    <div className="mx-auto max-w-7xl space-y-4 px-4 py-5 sm:px-6 sm:py-6">
      <OfflineBanner />
      <div className="flex items-center justify-between gap-2">
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-[#9aa4af] hover:text-white"
        >
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
          All Matches
        </Link>
        <button
          type="button"
          onClick={() => void refreshAll()}
          className="inline-flex items-center gap-1.5 rounded-md border border-[#222930] bg-[#101417] px-2.5 py-1 text-xs text-[#b9c4ce] hover:border-[#34404b] hover:text-white"
        >
          <RefreshCw className="h-3 w-3" aria-hidden="true" />
          Sync
        </button>
      </div>

      <ScoreboardHeader
        match={match}
        recentBalls={balls}
        connectionState={connectionState}
        lastSeq={lastSeq}
      />

      {/* Mobile Tabbed View (< lg) — 5-col grid so ALL tabs incl. Ask AI stay visible */}
      <div className="lg:hidden">
        <div
          role="tablist"
          aria-label="Match centre sections"
          className="kb-tablist mb-3 grid grid-cols-5 border-b border-[#1c2228] bg-[#0c0f12] rounded-t-md"
        >
          {MOBILE_TABS.map((tab, idx) => {
            const Icon = tab.icon;
            const selected = mobileTab === tab.id;
            return (
              <button
                key={tab.id}
                ref={(el) => {
                  mobileTabRefs.current[idx] = el;
                }}
                id={`mobile-tab-${tab.id}`}
                type="button"
                role="tab"
                aria-selected={selected}
                tabIndex={selected ? 0 : -1}
                onClick={() => setMobileTab(tab.id)}
                onKeyDown={(e) => handleMobileKeyDown(e, idx)}
                className={`kb-tab flex min-h-12 flex-col items-center justify-center gap-1 px-1 py-2 text-[11px] font-semibold transition-colors ${
                  selected ? "text-emerald-300" : "text-[#9aa4af] hover:text-white"
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span className="whitespace-nowrap">{tab.label}</span>
              </button>
            );
          })}
        </div>

        <div
          role="tabpanel"
          aria-labelledby={`mobile-tab-${mobileTab}`}
          className={
            mobileTab === "commentary"
              ? ""
              : "rounded-lg border border-[#222930] bg-[#101417] p-4"
          }
        >
          {mobileTab === "commentary" && (
            <BallByBallFeed balls={balls} maxHeightClass="max-h-[520px]" />
          )}
          {mobileTab === "predictions" && (
            <PredictionsPanel match={match} balls={balls} />
          )}
          {mobileTab === "leaderboard" && (
            <LeaderboardPanel rankings={rankings} />
          )}
          {mobileTab === "chat" && (
            <ChatPanel
              matchId={match.id}
              messages={messages}
              onMessageCreated={appendLocalMessage}
            />
          )}
          {mobileTab === "ask" && <AskMatchPanel matchId={match.id} />}
        </div>
      </div>

      {/* Desktop Two-Column Broadcast Layout (>= lg) */}
      <div className="hidden gap-4 lg:grid lg:grid-cols-[1fr_390px] lg:items-start">
        <BallByBallFeed balls={balls} maxHeightClass="max-h-[680px]" />

        <aside className="sticky top-[72px] overflow-hidden rounded-lg border border-[#222930] bg-[#101417]">
          <div
            role="tablist"
            aria-label="Match tools"
            className="kb-tablist grid grid-cols-4 border-b border-[#1c2228] bg-[#0c0f12]"
          >
            {SIDE_TABS.map((tab, idx) => {
              const Icon = tab.icon;
              const selected = sideTab === tab.id;
              return (
                <button
                  key={tab.id}
                  ref={(el) => {
                    desktopTabRefs.current[idx] = el;
                  }}
                  id={`desktop-tab-${tab.id}`}
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  tabIndex={selected ? 0 : -1}
                  onClick={() => setSideTab(tab.id)}
                  onKeyDown={(e) => handleDesktopKeyDown(e, idx)}
                  className={`kb-tab flex flex-col items-center gap-1 py-2.5 text-[11px] font-semibold transition-colors ${
                    selected ? "text-emerald-300" : "text-[#9aa4af] hover:text-white"
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{tab.label}</span>
                </button>
              );
            })}
          </div>

          <div
            role="tabpanel"
            aria-labelledby={`desktop-tab-${sideTab}`}
            className="p-4"
          >
            {sideTab === "predictions" && (
              <PredictionsPanel match={match} balls={balls} />
            )}
            {sideTab === "leaderboard" && (
              <LeaderboardPanel rankings={rankings} />
            )}
            {sideTab === "chat" && (
              <ChatPanel
                matchId={match.id}
                messages={messages}
                onMessageCreated={appendLocalMessage}
              />
            )}
            {sideTab === "ask" && <AskMatchPanel matchId={match.id} />}
          </div>
        </aside>
      </div>
    </div>
  );
}
