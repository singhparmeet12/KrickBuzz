"use client";

import { AlertTriangle, Clock, MessageSquare, Send, ShieldAlert } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useAuth } from "@/components/providers/AuthProvider";
import { useToast } from "@/components/providers/ToastProvider";
import { ApiError, sendChatMessage } from "@/lib/api";
import { formatShortTime } from "@/lib/cricket";
import type { ChatRecord } from "@/types/krikbuzz";

interface ChatPanelProps {
  matchId: string;
  messages: ChatRecord[];
  onMessageCreated: (msg: ChatRecord) => void;
}

export function ChatPanel({
  matchId,
  messages,
  onMessageCreated,
}: ChatPanelProps) {
  const { user } = useAuth();
  const { pushToast } = useToast();
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [errorState, setErrorState] = useState<{
    kind: "moderation" | "rate_limit" | "unavailable" | "generic";
    message: string;
    category?: string;
  } | null>(null);
  const [cooldown, setCooldown] = useState<number>(0);
  const listEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    listEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length]);

  useEffect(() => {
    if (cooldown <= 0) return;
    const timer = setTimeout(() => setCooldown((c) => Math.max(0, c - 1)), 1000);
    return () => clearTimeout(timer);
  }, [cooldown]);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const cleaned = text.trim();
    if (!user || !cleaned || sending || cooldown > 0) return;

    setSending(true);
    setErrorState(null);
    try {
      const saved = await sendChatMessage(matchId, cleaned);
      onMessageCreated(saved);
      setText("");
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 422) {
          setErrorState({
            kind: "moderation",
            message: err.message || "Your message violates the chat guidelines.",
            category: err.category,
          });
        } else if (err.status === 429) {
          const wait = Math.max(1, err.retryAfter ?? 10);
          setCooldown(wait);
          setErrorState({
            kind: "rate_limit",
            message: `Rate limit reached (max 5 messages / 10s). Try again in ${wait}s.`,
          });
        } else if (err.status === 503) {
          setErrorState({
            kind: "unavailable",
            message: err.message || "Chat moderation service is temporarily unavailable.",
          });
        } else {
          setErrorState({
            kind: "generic",
            message: err.message || "Could not send message.",
          });
        }
        pushToast(err.message, "error");
      } else {
        setErrorState({
          kind: "generic",
          message: "Could not send message.",
        });
      }
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="flex flex-col gap-3">
      <div className="kb-scroll h-[340px] space-y-2.5 overflow-y-auto rounded-lg border border-[#1c2228] bg-[#0c0f12] p-3">
        {messages.length === 0 ? (
          <div className="flex h-full flex-col items-center justify-center text-center">
            <MessageSquare className="h-6 w-6 text-[#4c5864]" aria-hidden="true" />
            <p className="mt-2 text-xs font-medium text-[#c5ced7]">
              No messages yet
            </p>
            <p className="mt-0.5 text-[11px] text-[#7c8793]">
              Start the fan conversation for this match.
            </p>
          </div>
        ) : (
          messages.map((msg) => {
            const isMine = user?.name === msg.displayName;
            return (
              <div
                key={msg.id}
                className={`rounded-md border px-3 py-2 text-xs ${
                  isMine
                    ? "border-emerald-500/25 bg-emerald-950/20"
                    : "border-[#1f262e] bg-[#12171c]"
                }`}
              >
                <div className="flex items-baseline justify-between gap-2">
                  <span className="truncate font-semibold text-white">
                    {msg.displayName}
                  </span>
                  <span className="shrink-0 font-mono text-[10px] tabular-nums text-[#6e7985]">
                    {formatShortTime(msg.createdAt)}
                  </span>
                </div>
                <p className="mt-1 break-words leading-relaxed text-[#d3dbe3]">
                  {msg.text}
                </p>
              </div>
            );
          })
        )}
        <div ref={listEndRef} />
      </div>

      {errorState && (
        <div
          role="alert"
          className={`flex items-start gap-2 rounded-md border px-3 py-2 text-xs ${
            errorState.kind === "moderation"
              ? "border-rose-500/40 bg-rose-950/30 text-rose-200"
              : errorState.kind === "rate_limit"
                ? "border-amber-500/40 bg-amber-950/30 text-amber-200"
                : "border-zinc-700 bg-zinc-900 text-zinc-200"
          }`}
        >
          {errorState.kind === "moderation" ? (
            <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-400" aria-hidden="true" />
          ) : errorState.kind === "rate_limit" ? (
            <Clock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" aria-hidden="true" />
          ) : (
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-zinc-400" aria-hidden="true" />
          )}
          <div>
            <p>{errorState.message}</p>
            {errorState.category && (
              <p className="mt-0.5 font-mono text-[10px] uppercase text-rose-300/80">
                Category: {errorState.category} · Not saved or broadcast
              </p>
            )}
          </div>
        </div>
      )}

      {!user ? (
        <div className="rounded-md border border-[#222930] bg-[#0c0f12] p-3 text-xs text-[#9aa4af]">
          <Link href="/login" className="font-semibold text-emerald-400 hover:underline">
            Log in
          </Link>{" "}
          or{" "}
          <Link href="/signup" className="font-semibold text-emerald-400 hover:underline">
            sign up
          </Link>{" "}
          to join the live fan chat.
        </div>
      ) : (
        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-1.5">
          <label htmlFor="chat-input" className="sr-only">
            Send a message to fan chat
          </label>
          <div className="flex gap-2">
            <input
              id="chat-input"
              type="text"
              maxLength={500}
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="React to the match…"
              disabled={sending || cooldown > 0}
              className="h-9 min-w-0 flex-1 rounded-md border border-[#2a333d] bg-[#0c0f12] px-3 text-sm text-white placeholder:text-[#66717d] focus:border-emerald-500 focus:outline-none disabled:opacity-60"
            />
            <button
              type="submit"
              disabled={sending || cooldown > 0 || !text.trim()}
              aria-label="Send chat message"
              className="inline-flex h-9 w-10 shrink-0 items-center justify-center rounded-md bg-emerald-600 text-white transition-colors hover:bg-emerald-500 disabled:cursor-not-allowed disabled:bg-zinc-800 disabled:text-zinc-500"
            >
              <Send className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
          <div className="flex items-center justify-between text-[10px] text-[#6e7985]">
            <span>AI-moderated · Max 5 msgs / 10s</span>
            <span className="font-mono tabular-nums">
              {cooldown > 0 ? `Wait ${cooldown}s` : `${text.length}/500`}
            </span>
          </div>
        </form>
      )}
    </div>
  );
}
