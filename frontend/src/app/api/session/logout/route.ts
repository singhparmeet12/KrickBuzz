import { NextRequest, NextResponse } from "next/server";
import { clearAuthCookie, validateSameOrigin } from "@/lib/server-auth";

export async function POST(req: NextRequest) {
  const originError = validateSameOrigin(req);
  if (originError) return originError;

  const res = NextResponse.json({ ok: true }, { status: 200 });
  clearAuthCookie(res);
  return res;
}
