import { cookies } from "next/headers";
import { NextRequest, NextResponse } from "next/server";

export const AUTH_COOKIE_NAME = "krikbuzz_token";
export const MATCH_ID_RE = /^[A-Za-z0-9_-]{1,64}$/;

// Mirrors Django SIMPLE_JWT default ACCESS_TOKEN_LIFETIME (60 minutes).
const MAX_AGE_SECONDS = 60 * 60;

/**
 * Defense-in-depth CSRF check for cookie-authenticated BFF Route Handlers.
 * Blocks cross-site Sec-Fetch-Site requests and mismatched Origin headers.
 */
export function validateSameOrigin(req: NextRequest): NextResponse | null {
  const fetchSite = req.headers.get("sec-fetch-site");
  if (fetchSite === "cross-site") {
    return NextResponse.json(
      { detail: "Cross-site request blocked." },
      { status: 403 }
    );
  }

  const origin = req.headers.get("origin");
  if (!origin) {
    return null;
  }

  const forwardedHost = req.headers.get("x-forwarded-host");
  const host = (forwardedHost || req.headers.get("host") || "").split(",")[0].trim();
  if (!host) {
    return NextResponse.json(
      { detail: "Unable to verify request origin." },
      { status: 403 }
    );
  }

  try {
    const originHost = new URL(origin).host;
    if (originHost.toLowerCase() !== host.toLowerCase()) {
      return NextResponse.json(
        { detail: "Cross-origin request blocked." },
        { status: 403 }
      );
    }
  } catch {
    return NextResponse.json(
      { detail: "Malformed Origin header." },
      { status: 403 }
    );
  }

  return null;
}

export async function getServerToken(): Promise<string | null> {
  const store = await cookies();
  return store.get(AUTH_COOKIE_NAME)?.value ?? null;
}

export function attachAuthCookie(res: NextResponse, token: string): void {
  res.cookies.set(AUTH_COOKIE_NAME, token, {
    httpOnly: true,
    sameSite: "lax",
    secure: process.env.NODE_ENV === "production",
    path: "/",
    maxAge: MAX_AGE_SECONDS,
  });
}

export function clearAuthCookie(res: NextResponse): void {
  res.cookies.set(AUTH_COOKIE_NAME, "", {
    httpOnly: true,
    sameSite: "lax",
    secure: process.env.NODE_ENV === "production",
    path: "/",
    maxAge: 0,
  });
}
