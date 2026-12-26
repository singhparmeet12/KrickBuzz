export function getApiBaseUrl(): string {
  const raw =
    process.env.NEXT_PUBLIC_API_BASE_URL?.trim() || "http://localhost:8000";
  return raw.replace(/\/+$/, "");
}

export function getInternalApiBaseUrl(): string {
  const raw =
    process.env.INTERNAL_API_BASE_URL?.trim() ||
    process.env.NEXT_PUBLIC_API_BASE_URL?.trim() ||
    "http://localhost:8000";
  return raw.replace(/\/+$/, "");
}

export function getWsBaseUrl(): string {
  const raw =
    process.env.NEXT_PUBLIC_WS_BASE_URL?.trim() ||
    getApiBaseUrl().replace(/^http/i, "ws");
  return raw.replace(/\/+$/, "");
}

export function buildMatchWsUrl(matchId: string, since: number): string {
  const params = new URLSearchParams({
    matchId,
    since: String(Math.max(0, since)),
  });
  return `${getWsBaseUrl()}/ws?${params.toString()}`;
}
