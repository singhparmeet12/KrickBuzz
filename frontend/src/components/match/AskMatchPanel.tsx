"use client";

import { AlertCircle, Bot, Loader2, Send } from "lucide-react";
import { useState, type FormEvent } from "react";
import { ApiError, askTheMatch } from "@/lib/api";

const SUGGESTED_QUESTIONS = [
  "Who is the top scorer?",
  "Who has taken the most wickets?",
  "What is the current run rate?",
  "How many boundaries have been scored?",
  "What happened in the last five overs?",
];

export function AskMatchPanel({ matchId }: { matchId: string }) {
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<string | null>(null);
  const [askedQuestion, setAskedQuestion] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runQuestion = async (raw: string) => {
    const cleaned = raw.trim();
    if (!cleaned || loading) return;

    setLoading(true);
    setError(null);
    setAskedQuestion(cleaned);
    setAnswer(null);

    try {
      const res = await askTheMatch(matchId, cleaned);
      setAnswer(res.answer);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "The match assistant is temporarily unavailable."
      );
    } finally {
      setLoading(false);
    }
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    void runQuestion(question);
  };

  return (
    <div className="space-y-3.5">
      <div className="flex items-start gap-2">
        <Bot className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" aria-hidden="true" />
        <div>
          <h3 className="text-sm font-semibold text-white">Ask the Match</h3>
          <p className="text-xs text-[#7c8793]">
            Grounded strictly in persisted match records — never invents stats.
          </p>
        </div>
      </div>

      <div className="flex flex-wrap gap-1.5">
        {SUGGESTED_QUESTIONS.map((q) => (
          <button
            key={q}
            type="button"
            disabled={loading}
            onClick={() => {
              setQuestion(q);
              void runQuestion(q);
            }}
            className="rounded border border-[#252e37] bg-[#0c0f12] px-2.5 py-1 text-left text-[11px] text-[#b9c4ce] transition-colors hover:border-emerald-500/40 hover:text-white disabled:opacity-50"
          >
            {q}
          </button>
        ))}
      </div>

      <form onSubmit={handleSubmit} className="space-y-1.5">
        <label htmlFor="ask-input" className="sr-only">
          Ask a question about this match
        </label>
        <div className="flex gap-2">
          <input
            id="ask-input"
            type="text"
            maxLength={300}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ask about score, run rate, wickets…"
            disabled={loading}
            className="h-9 min-w-0 flex-1 rounded-md border border-[#2a333d] bg-[#0c0f12] px-3 text-sm text-white placeholder:text-[#66717d] focus:border-emerald-500 focus:outline-none"
          />
          <button
            type="submit"
            disabled={loading || !question.trim()}
            aria-label="Ask match question"
            className="inline-flex h-9 w-10 shrink-0 items-center justify-center rounded-md bg-emerald-600 text-white transition-colors hover:bg-emerald-500 disabled:cursor-not-allowed disabled:bg-zinc-800 disabled:text-zinc-500"
          >
            {loading ? (
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            ) : (
              <Send className="h-4 w-4" aria-hidden="true" />
            )}
          </button>
        </div>
        <p className="text-right font-mono text-[10px] tabular-nums text-[#6e7985]">
          {question.length}/300
        </p>
      </form>

      {loading && (
        <div className="rounded-lg border border-[#222930] bg-[#0c0f12] p-3 text-xs text-[#9aa4af]">
          Querying match database and generating grounded response…
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-950/20 p-3 text-xs text-amber-200"
        >
          <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" aria-hidden="true" />
          <span>{error}</span>
        </div>
      )}

      {answer && (
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-950/15 p-3.5 text-sm leading-relaxed text-[#e6edf3]">
          {askedQuestion && (
            <p className="mb-1.5 text-[11px] font-medium text-emerald-300/90">
              {askedQuestion}
            </p>
          )}
          <p>{answer}</p>
        </div>
      )}
    </div>
  );
}
