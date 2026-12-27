"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  fetchChatHistory,
  fetchLeaderboard,
  fetchMatchBalls,
  fetchMatches,
} from "@/lib/api";
import { buildMatchWsUrl } from "@/lib/config";
import type {
  BallRecord,
  ChatRecord,
  ConnectionState,
  LeaderboardEntry,
  MatchSummary,
  WsBallEvent,
  WsEvent,
} from "@/types/krikbuzz";

interface UseMatchLiveResult {
  match: MatchSummary | null;
  balls: BallRecord[];
  rankings: LeaderboardEntry[];
  messages: ChatRecord[];
  connectionState: ConnectionState;
  lastSeq: number;
  loading: boolean;
  notFound: boolean;
  error: string | null;
  refreshAll: () => Promise<void>;
  appendLocalMessage: (msg: ChatRecord) => void;
}

const MAX_RECONNECT_DELAY_MS = 10000;
const REST_POLL_INTERVAL_MS = 5000;
const INITIAL_BALLS_WINDOW = 60;
const MAX_LIVE_BALLS = 120;

function ballFromWsEvent(event: WsBallEvent): BallRecord {
  if (event.ball) {
    return {
      ...event.ball,
      commentary: event.ball.commentary ?? null,
    };
  }
  return {
    seq: event.seq,
    innings: event.innings,
    overNumber: event.over,
    ballNumber: event.ballNumber,
    batterRuns: event.batterRuns,
    extraRuns: event.extraRuns,
    totalRuns: event.totalRuns,
    extraType: event.extraType,
    isLegal: event.isLegal,
    isWicket: event.isWicket,
    dismissalType: event.dismissalType,
    striker: event.striker,
    nonStriker: event.nonStriker,
    bowler: event.bowler,
    createdAt: event.createdAt,
    commentary: null,
  };
}

function mergeBalls(existing: BallRecord[], incoming: BallRecord[]): BallRecord[] {
  if (incoming.length === 0) return existing;
  const bySeq = new Map<number, BallRecord>();
  for (const ball of existing) {
    bySeq.set(ball.seq, ball);
  }
  for (const ball of incoming) {
    const prev = bySeq.get(ball.seq);
    bySeq.set(ball.seq, {
      ...ball,
      // Keep any commentary that already arrived via WebSocket or prior REST fetch.
      commentary: ball.commentary ?? prev?.commentary ?? null,
    });
  }
  return Array.from(bySeq.values())
    .sort((a, b) => a.seq - b.seq)
    .slice(-MAX_LIVE_BALLS);
}

export function useMatchLive(matchId: string): UseMatchLiveResult {
  const [match, setMatch] = useState<MatchSummary | null>(null);
  const [balls, setBalls] = useState<BallRecord[]>([]);
  const [rankings, setRankings] = useState<LeaderboardEntry[]>([]);
  const [messages, setMessages] = useState<ChatRecord[]>([]);
  const [connectionState, setConnectionState] = useState<ConnectionState>("connecting");
  const [lastSeq, setLastSeq] = useState<number>(0);
  const [loading, setLoading] = useState<boolean>(true);
  const [notFound, setNotFound] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const lastSeqRef = useRef<number>(0);
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const pollTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const retryAttemptRef = useRef<number>(0);
  const unmountedRef = useRef<boolean>(false);
  const connectionStateRef = useRef<ConnectionState>("connecting");

  const updateConnectionState = useCallback((next: ConnectionState) => {
    connectionStateRef.current = next;
    setConnectionState(next);
  }, []);

  const appendLocalMessage = useCallback((msg: ChatRecord) => {
    setMessages((prev) => {
      if (prev.some((m) => m.id === msg.id)) return prev;
      return [...prev, msg];
    });
  }, []);

  const hydrate = useCallback(
    async (signal?: AbortSignal) => {
      try {
        // Fetch lightweight summary, leaderboard, and recent chat first so mobile
        // devices never download 1,000+ historical loop balls on initial load.
        const [matchesRes, leaderboardRes, chatRes] = await Promise.all([
          fetchMatches(signal),
          fetchLeaderboard(matchId, signal),
          fetchChatHistory(matchId, 30, signal),
        ]);

        if (unmountedRef.current) return;

        const found = matchesRes.find((m) => m.id === matchId) ?? null;
        if (!found) {
          setNotFound(true);
          setMatch(null);
          setLoading(false);
          return;
        }

        const initialSince = Math.max(0, (found.lastSeq ?? 0) - INITIAL_BALLS_WINDOW);
        const ballsRes = await fetchMatchBalls(matchId, initialSince, signal);
        if (unmountedRef.current) return;

        const latestBall = ballsRes.balls[ballsRes.balls.length - 1];
        setNotFound(false);
        setError(null);
        setMatch((prev) => ({
          ...found,
          currentStriker: found.currentStriker ?? prev?.currentStriker ?? latestBall?.striker,
          currentNonStriker:
            found.currentNonStriker ?? prev?.currentNonStriker ?? latestBall?.nonStriker,
          currentBowler: found.currentBowler ?? prev?.currentBowler ?? latestBall?.bowler,
        }));
        setBalls((prev) => mergeBalls(prev, ballsRes.balls));
        setRankings(leaderboardRes.rankings);
        setMessages((prev) => {
          const map = new Map<string, ChatRecord>();
          for (const m of chatRes.messages) map.set(m.id, m);
          for (const m of prev) if (!map.has(m.id)) map.set(m.id, m);
          return Array.from(map.values()).sort((a, b) =>
            a.createdAt.localeCompare(b.createdAt)
          );
        });

        const maxSeq = Math.max(
          lastSeqRef.current,
          found.lastSeq ?? 0,
          latestBall?.seq ?? 0
        );
        lastSeqRef.current = maxSeq;
        setLastSeq(maxSeq);
        setLoading(false);
      } catch (err) {
        if ((err as Error).name === "AbortError" || unmountedRef.current) return;
        setError((err as Error).message || "Unable to load live match data.");
        setLoading(false);
      }
    },
    [matchId]
  );

  const refreshFallback = useCallback(async () => {
    try {
      const [matchesRes, ballsRes, leaderboardRes] = await Promise.all([
        fetchMatches(),
        fetchMatchBalls(matchId, lastSeqRef.current),
        fetchLeaderboard(matchId),
      ]);
      if (unmountedRef.current) return;

      const found = matchesRes.find((m) => m.id === matchId);
      if (found) {
        setMatch((prev) => ({ ...prev, ...found }));
      }
      if (ballsRes.balls.length > 0) {
        setBalls((prev) => mergeBalls(prev, ballsRes.balls));
        const newest = ballsRes.balls[ballsRes.balls.length - 1];
        if (newest.seq > lastSeqRef.current) {
          lastSeqRef.current = newest.seq;
          setLastSeq(newest.seq);
        }
      }
      setRankings(leaderboardRes.rankings);
    } catch {
      // Transient fallback poll errors are ignored while WS retry runs.
    }
  }, [matchId]);

  useEffect(() => {
    unmountedRef.current = false;
    lastSeqRef.current = 0;
    retryAttemptRef.current = 0;
    setLoading(true);
    setNotFound(false);
    setError(null);
    setBalls([]);
    setMessages([]);
    setRankings([]);
    setLastSeq(0);

    const controller = new AbortController();

    const clearReconnectTimer = () => {
      if (reconnectTimerRef.current) {
        clearTimeout(reconnectTimerRef.current);
        reconnectTimerRef.current = null;
      }
    };

    const connectWs = () => {
      if (unmountedRef.current) return;
      clearReconnectTimer();

      if (wsRef.current) {
        wsRef.current.onclose = null;
        wsRef.current.close();
        wsRef.current = null;
      }

      const wsUrl = buildMatchWsUrl(matchId, lastSeqRef.current);
      updateConnectionState(retryAttemptRef.current === 0 ? "connecting" : "reconnecting");

      let socket: WebSocket;
      try {
        socket = new WebSocket(wsUrl);
      } catch {
        updateConnectionState("offline");
        scheduleReconnect();
        return;
      }

      wsRef.current = socket;

      socket.onopen = () => {
        if (unmountedRef.current) {
          socket.close();
          return;
        }
        retryAttemptRef.current = 0;
        updateConnectionState("live");
      };

      socket.onmessage = (event) => {
        if (unmountedRef.current) return;
        let data: WsEvent;
        try {
          data = JSON.parse(event.data as string) as WsEvent;
        } catch {
          return;
        }

        if (data.type === "ball") {
          const incomingBall = ballFromWsEvent(data);
          setBalls((prev) => {
            if (prev.some((b) => b.seq === incomingBall.seq)) return prev;
            return mergeBalls(prev, [incomingBall]);
          });
          if (data.seq > lastSeqRef.current) {
            lastSeqRef.current = data.seq;
            setLastSeq(data.seq);
          }
          if (data.match) {
            setMatch(data.match);
          }
        } else if (data.type === "commentary") {
          setBalls((prev) =>
            prev.map((ball) =>
              ball.seq === data.seq
                ? {
                    ...ball,
                    commentary: {
                      text: data.text,
                      source: data.source,
                      status: data.source === "ai" ? "GENERATED" : "FALLBACK",
                      createdAt: data.createdAt,
                    },
                  }
                : ball
            )
          );
        } else if (data.type === "leaderboard") {
          setRankings(data.rankings);
        } else if (data.type === "chat") {
          setMessages((prev) => {
            if (prev.some((m) => m.id === data.message.id)) return prev;
            return [
              ...prev,
              {
                id: data.message.id,
                matchId: data.matchId,
                displayName: data.message.displayName,
                text: data.message.text,
                moderationStatus: "APPROVED",
                createdAt: data.message.createdAt,
              },
            ];
          });
        }
      };

      socket.onclose = (ev) => {
        if (unmountedRef.current) return;
        wsRef.current = null;
        // Stop retrying if server explicitly rejected unknown match.
        if (ev.code === 4404) {
          setNotFound(true);
          updateConnectionState("offline");
          return;
        }
        updateConnectionState("reconnecting");
        scheduleReconnect();
      };

      socket.onerror = () => {
        // onclose will trigger immediately after onerror in browsers.
      };
    };

    const scheduleReconnect = () => {
      if (unmountedRef.current) return;
      const attempt = retryAttemptRef.current;
      const delay = Math.min(1000 * Math.pow(1.6, attempt), MAX_RECONNECT_DELAY_MS);
      retryAttemptRef.current += 1;
      reconnectTimerRef.current = setTimeout(() => {
        connectWs();
      }, delay);
    };

    // Hydrate from REST first so `lastSeqRef` is populated, then open single shared WS.
    void hydrate(controller.signal).then(() => {
      if (!unmountedRef.current) {
        connectWs();
      }
    });

    // REST fallback poll only activates while WS is not live.
    pollTimerRef.current = setInterval(() => {
      if (!unmountedRef.current && connectionStateRef.current !== "live") {
        void refreshFallback();
      }
    }, REST_POLL_INTERVAL_MS);

    return () => {
      unmountedRef.current = true;
      controller.abort();
      clearReconnectTimer();
      if (pollTimerRef.current) {
        clearInterval(pollTimerRef.current);
        pollTimerRef.current = null;
      }
      if (wsRef.current) {
        wsRef.current.onclose = null;
        wsRef.current.close();
        wsRef.current = null;
      }
    };
  }, [matchId, hydrate, refreshFallback, updateConnectionState]);

  const refreshAll = useCallback(async () => {
    await hydrate();
  }, [hydrate]);

  return {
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
  };
}
