import { NextResponse } from "next/server";
import { getInternalApiBaseUrl } from "@/lib/config";
import { clearAuthCookie, getServerToken } from "@/lib/server-auth";

export async function GET() {
  const token = await getServerToken();
  if (!token) {
    return NextResponse.json({ user: null }, { status: 200 });
  }

  try {
    const upstream = await fetch(`${getInternalApiBaseUrl()}/api/auth/me`, {
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    });

    if (upstream.status === 401) {
      const res = NextResponse.json({ user: null }, { status: 200 });
      clearAuthCookie(res);
      return res;
    }

    if (!upstream.ok) {
      return NextResponse.json({ user: null }, { status: 200 });
    }

    const data = await upstream.json();
    return NextResponse.json({ user: data.user ?? null }, { status: 200 });
  } catch {
    return NextResponse.json({ user: null }, { status: 200 });
  }
}
