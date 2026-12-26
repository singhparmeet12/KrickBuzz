import { NextRequest, NextResponse } from "next/server";
import { getInternalApiBaseUrl } from "@/lib/config";
import { clearAuthCookie, getServerToken } from "@/lib/server-auth";

export async function POST(
  req: NextRequest,
  context: { params: Promise<{ id: string }> }
) {
  const token = await getServerToken();
  if (!token) {
    return NextResponse.json(
      { detail: "Please sign in to submit a prediction." },
      { status: 401 }
    );
  }

  try {
    const { id } = await context.params;
    const body = await req.json();
    const upstream = await fetch(
      `${getInternalApiBaseUrl()}/api/matches/${encodeURIComponent(id)}/predictions`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          innings: body.innings,
          over: body.over,
          bucket: body.bucket,
        }),
        cache: "no-store",
      }
    );

    const data = await upstream.json().catch(() => ({}));
    const res = NextResponse.json(data, { status: upstream.status });
    if (upstream.status === 401) {
      clearAuthCookie(res);
    }
    return res;
  } catch {
    return NextResponse.json(
      { detail: "Unable to reach prediction service." },
      { status: 503 }
    );
  }
}
