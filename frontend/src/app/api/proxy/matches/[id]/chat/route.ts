import { NextRequest, NextResponse } from "next/server";
import { getInternalApiBaseUrl } from "@/lib/config";
import {
  MATCH_ID_RE,
  clearAuthCookie,
  getServerToken,
  validateSameOrigin,
} from "@/lib/server-auth";

export async function POST(
  req: NextRequest,
  context: { params: Promise<{ id: string }> }
) {
  const originError = validateSameOrigin(req);
  if (originError) return originError;

  const token = await getServerToken();
  if (!token) {
    return NextResponse.json(
      { detail: "Please sign in to send chat messages." },
      { status: 401 }
    );
  }

  try {
    const { id } = await context.params;
    if (!MATCH_ID_RE.test(id)) {
      return NextResponse.json({ detail: "Invalid match ID." }, { status: 400 });
    }
    const body = await req.json();
    const upstream = await fetch(
      `${getInternalApiBaseUrl()}/api/matches/${encodeURIComponent(id)}/chat`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ text: body.text }),
        cache: "no-store",
      }
    );

    const data = await upstream.json().catch(() => ({}));
    const res = NextResponse.json(data, { status: upstream.status });
    const retryAfter = upstream.headers.get("Retry-After");
    if (retryAfter) {
      res.headers.set("Retry-After", retryAfter);
    }
    if (upstream.status === 401) {
      clearAuthCookie(res);
    }
    return res;
  } catch {
    return NextResponse.json(
      { detail: "Unable to reach chat service." },
      { status: 503 }
    );
  }
}
