import { NextRequest, NextResponse } from "next/server";
import { getInternalApiBaseUrl } from "@/lib/config";
import { attachAuthCookie, validateSameOrigin } from "@/lib/server-auth";

export async function POST(req: NextRequest) {
  const originError = validateSameOrigin(req);
  if (originError) return originError;

  try {
    const body = await req.json();
    const upstream = await fetch(`${getInternalApiBaseUrl()}/api/auth/signup`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      // Never forward any role field from client signup requests.
      body: JSON.stringify({
        name: body.name,
        email: body.email,
        password: body.password,
      }),
      cache: "no-store",
    });

    const data = await upstream.json().catch(() => ({}));
    if (!upstream.ok) {
      return NextResponse.json(data, { status: upstream.status });
    }

    const res = NextResponse.json({ user: data.user }, { status: 201 });
    attachAuthCookie(res, data.token);
    return res;
  } catch {
    return NextResponse.json(
      { detail: "Unable to reach authentication service." },
      { status: 503 }
    );
  }
}
