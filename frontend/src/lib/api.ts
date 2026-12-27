import { getApiBaseUrl } from "./config";
import type {
  AskResponse,
  BallRecord,
  ChatRecord,
  LeaderboardEntry,
  MatchSummary,
  PredictionBucket,
  PredictionRecord,
  PublicUser,
} from "@/types/krikbuzz";

export interface ApiErrorBody {
  detail?: string;
  error?: string;
  category?: string;
  retryAfter?: number;
  [key: string]: unknown;
}

export class ApiError extends Error {
  status: number;
  code?: string;
  category?: string;
  retryAfter?: number;
  fieldErrors?: Record<string, string[]>;

  constructor(status: number, body: ApiErrorBody, fallbackMessage: string) {
    const firstFieldError = extractFirstFieldError(body);
    super(
      (typeof body.detail === "string" && body.detail) ||
        firstFieldError ||
        fallbackMessage
    );
    this.name = "ApiError";
    this.status = status;
    this.code = typeof body.error === "string" ? body.error : undefined;
    this.category = typeof body.category === "string" ? body.category : undefined;
    this.retryAfter = typeof body.retryAfter === "number" ? body.retryAfter : undefined;

    const fields: Record<string, string[]> = {};
    for (const [key, value] of Object.entries(body)) {
      if (Array.isArray(value) && value.every((v) => typeof v === "string")) {
        fields[key] = value;
      }
    }
    if (Object.keys(fields).length > 0) {
      this.fieldErrors = fields;
    }
  }
}

function extractFirstFieldError(body: ApiErrorBody): string | null {
  for (const [key, value] of Object.entries(body)) {
    if (Array.isArray(value) && typeof value[0] === "string") {
      return `${key}: ${value[0]}`;
    }
  }
  return null;
}

const REQUEST_TIMEOUT_MS = 25000;

async function requestJson<T>(
  url: string,
  options: RequestInit = {},
  fallbackMessage = "Request failed."
): Promise<T> {
  const controller = new AbortController();
  let timedOut = false;
  const timeoutId = globalThis.setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, REQUEST_TIMEOUT_MS);

  const callerSignal = options.signal;
  const handleCallerAbort = () => controller.abort();
  if (callerSignal) {
    if (callerSignal.aborted) {
      globalThis.clearTimeout(timeoutId);
      controller.abort();
    } else {
      callerSignal.addEventListener("abort", handleCallerAbort, { once: true });
    }
  }

  let res: Response;
  try {
    res = await fetch(url, {
      ...options,
      signal: controller.signal,
      headers: {
        "Content-Type": "application/json",
        ...(options.headers ?? {}),
      },
      cache: "no-store",
    });
  } catch (err) {
    if (timedOut) {
      throw new ApiError(
        408,
        {
          detail:
            "The live server took too long to respond. Please check your connection and tap Retry.",
        },
        "Connection timed out."
      );
    }
    if ((err as Error).name === "AbortError") {
      throw err;
    }
    const isOffline =
      typeof navigator !== "undefined" && navigator.onLine === false;
    throw new ApiError(
      0,
      {
        detail: isOffline
          ? "You appear to be offline. Reconnect to the internet and try again."
          : "Unable to reach the live match server. It may be waking up — please retry in a moment.",
      },
      fallbackMessage
    );
  } finally {
    globalThis.clearTimeout(timeoutId);
    if (callerSignal) {
      callerSignal.removeEventListener("abort", handleCallerAbort);
    }
  }

  if (!res.ok) {
    let body: ApiErrorBody = {};
    try {
      body = (await res.json()) as ApiErrorBody;
    } catch {
      body = {};
    }
    const retryHeader = res.headers.get("Retry-After");
    if (retryHeader && body.retryAfter === undefined) {
      const parsed = Number(retryHeader);
      if (Number.isFinite(parsed)) {
        body.retryAfter = parsed;
      }
    }
    throw new ApiError(res.status, body, fallbackMessage);
  }

  return (await res.json()) as T;
}

// ---------------------------------------------------------------------------
// Public Django REST API calls
// ---------------------------------------------------------------------------
export function fetchHealth(signal?: AbortSignal): Promise<{ status: string }> {
  return requestJson(`${getApiBaseUrl()}/api/health`, { signal }, "Health check failed.");
}

export function fetchMatches(signal?: AbortSignal): Promise<MatchSummary[]> {
  return requestJson(`${getApiBaseUrl()}/api/matches`, { signal }, "Unable to load matches.");
}

export function fetchMatchBalls(
  matchId: string,
  since = 0,
  signal?: AbortSignal
): Promise<{ balls: BallRecord[] }> {
  const qs = new URLSearchParams({ since: String(Math.max(0, since)) });
  return requestJson(
    `${getApiBaseUrl()}/api/matches/${encodeURIComponent(matchId)}/balls?${qs.toString()}`,
    { signal },
    "Unable to load match deliveries."
  );
}

export function fetchLeaderboard(
  matchId: string,
  signal?: AbortSignal
): Promise<{ matchId: string; rankings: LeaderboardEntry[] }> {
  return requestJson(
    `${getApiBaseUrl()}/api/matches/${encodeURIComponent(matchId)}/leaderboard`,
    { signal },
    "Unable to load leaderboard."
  );
}

export function fetchChatHistory(
  matchId: string,
  limit = 50,
  signal?: AbortSignal
): Promise<{ matchId: string; messages: ChatRecord[] }> {
  return requestJson(
    `${getApiBaseUrl()}/api/matches/${encodeURIComponent(matchId)}/chat?limit=${limit}`,
    { signal },
    "Unable to load chat messages."
  );
}

export function askTheMatch(
  matchId: string,
  question: string,
  signal?: AbortSignal
): Promise<AskResponse> {
  return requestJson(
    `${getApiBaseUrl()}/api/matches/${encodeURIComponent(matchId)}/ask`,
    {
      method: "POST",
      body: JSON.stringify({ question }),
      signal,
    },
    "The match assistant could not answer right now."
  );
}

// ---------------------------------------------------------------------------
// HttpOnly Cookie Auth BFF routes (keeps Django JWT out of browser JS)
// ---------------------------------------------------------------------------
export function sessionLogin(
  email: string,
  password: string
): Promise<{ user: PublicUser }> {
  return requestJson(
    "/api/session/login",
    { method: "POST", body: JSON.stringify({ email, password }) },
    "Invalid email or password."
  );
}

export function sessionSignup(
  name: string,
  email: string,
  password: string
): Promise<{ user: PublicUser }> {
  return requestJson(
    "/api/session/signup",
    { method: "POST", body: JSON.stringify({ name, email, password }) },
    "Unable to create account."
  );
}

export function sessionLogout(): Promise<{ ok: boolean }> {
  return requestJson("/api/session/logout", { method: "POST" }, "Logout failed.");
}

export function fetchSessionUser(
  signal?: AbortSignal
): Promise<{ user: PublicUser | null }> {
  return requestJson("/api/session/me", { signal }, "Unable to verify session.");
}

export function submitPrediction(
  matchId: string,
  payload: { innings: number; over: number; bucket: PredictionBucket }
): Promise<PredictionRecord> {
  return requestJson(
    `/api/proxy/matches/${encodeURIComponent(matchId)}/predictions`,
    { method: "POST", body: JSON.stringify(payload) },
    "Unable to submit prediction."
  );
}

export function sendChatMessage(
  matchId: string,
  text: string
): Promise<ChatRecord> {
  return requestJson(
    `/api/proxy/matches/${encodeURIComponent(matchId)}/chat`,
    { method: "POST", body: JSON.stringify({ text }) },
    "Unable to send message."
  );
}
