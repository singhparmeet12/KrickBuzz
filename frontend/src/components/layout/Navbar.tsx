"use client";

import { LogIn, LogOut, Radio, User } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useAuth } from "@/components/providers/AuthProvider";
import { useToast } from "@/components/providers/ToastProvider";

export function Navbar() {
  const pathname = usePathname();
  const router = useRouter();
  const { user, loading, logout } = useAuth();
  const { pushToast } = useToast();

  const handleLogout = async () => {
    try {
      await logout();
      pushToast("Signed out.", "info");
      router.refresh();
    } catch {
      pushToast("Could not sign out right now.", "error");
    }
  };

  return (
    <header className="sticky top-0 z-40 border-b border-[#1c2228] bg-[#080a0c]/95 backdrop-blur-sm">
      <div className="mx-auto flex h-14 max-w-7xl items-center justify-between gap-3 px-4 sm:px-6">
        <div className="flex min-w-0 items-center gap-6">
          <Link
            href="/"
            className="flex shrink-0 items-center gap-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500"
          >
            <span className="flex h-7 w-7 items-center justify-center rounded border border-emerald-500/40 bg-emerald-500/15 text-emerald-400">
              <Radio className="h-4 w-4" aria-hidden="true" />
            </span>
            <span className="text-sm font-bold tracking-[0.12em] text-white sm:text-base">
              KRICKBUZZ <span className="text-emerald-400">LIVE</span>
            </span>
          </Link>

          <nav aria-label="Primary" className="hidden items-center gap-1 sm:flex">
            <Link
              href="/"
              className={`rounded-md px-3 py-1.5 text-sm font-medium transition-colors ${
                pathname === "/"
                  ? "bg-[#151a1f] text-white"
                  : "text-[#9aa4af] hover:text-white"
              }`}
            >
              Matches
            </Link>
            <Link
              href="/matches/demo"
              className={`rounded-md px-3 py-1.5 text-sm font-medium transition-colors ${
                pathname?.startsWith("/matches/")
                  ? "bg-[#151a1f] text-white"
                  : "text-[#9aa4af] hover:text-white"
              }`}
            >
              Live Centre
            </Link>
          </nav>
        </div>

        <div className="flex shrink-0 items-center gap-2">
          {loading ? (
            <div className="h-8 w-20 animate-pulse rounded-md bg-[#151a1f]" />
          ) : user ? (
            <div className="flex items-center gap-2">
              <span className="hidden items-center gap-1.5 rounded-md border border-[#222930] bg-[#101417] px-2.5 py-1.5 text-xs font-medium text-[#d3dbe3] md:inline-flex">
                <User className="h-3.5 w-3.5 text-emerald-400" aria-hidden="true" />
                <span className="max-w-[120px] truncate">{user.name}</span>
              </span>
              <button
                type="button"
                onClick={() => void handleLogout()}
                className="inline-flex h-8 items-center gap-1.5 rounded-md border border-[#222930] bg-[#101417] px-3 text-xs font-medium text-[#d3dbe3] transition-colors hover:border-[#34404b] hover:text-white"
              >
                <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Sign out</span>
              </button>
            </div>
          ) : (
            <>
              <Link
                href="/login"
                className="inline-flex h-8 items-center gap-1.5 rounded-md border border-[#222930] bg-[#101417] px-3 text-xs font-medium text-[#d3dbe3] transition-colors hover:border-[#34404b] hover:text-white"
              >
                <LogIn className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Log in</span>
              </Link>
              <Link
                href="/signup"
                className="inline-flex h-8 items-center rounded-md bg-emerald-600 px-3 text-xs font-semibold text-white transition-colors hover:bg-emerald-500"
              >
                Sign up
              </Link>
            </>
          )}
        </div>
      </div>
    </header>
  );
}
