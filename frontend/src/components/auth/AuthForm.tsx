"use client";

import { AlertCircle, Loader2, Radio } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { useAuth } from "@/components/providers/AuthProvider";
import { useToast } from "@/components/providers/ToastProvider";
import { ApiError } from "@/lib/api";

export function AuthForm({ mode }: { mode: "login" | "signup" }) {
  const isSignup = mode === "signup";
  const router = useRouter();
  const { login, signup } = useAuth();
  const { pushToast } = useToast();

  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);

    try {
      const user = isSignup
        ? await signup(name.trim(), email.trim(), password)
        : await login(email.trim(), password);
      pushToast(`Welcome, ${user.name}!`, "success");
      router.push("/matches/demo");
      router.refresh();
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : isSignup
            ? "Could not create account."
            : "Could not sign in."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="mx-auto flex min-h-[calc(100vh-130px)] max-w-md flex-col justify-center px-4 py-12">
      <div className="rounded-lg border border-[#222930] bg-[#101417] p-6 sm:p-7">
        <div className="mb-6">
          <span className="inline-flex h-8 w-8 items-center justify-center rounded border border-emerald-500/40 bg-emerald-500/15 text-emerald-400">
            <Radio className="h-4 w-4" aria-hidden="true" />
          </span>
          <h1 className="mt-4 text-xl font-bold text-white">
            {isSignup ? "Create your fan account" : "Sign in to Krikbuzz Live"}
          </h1>
          <p className="mt-1 text-xs text-[#9aa4af]">
            {isSignup
              ? "Predict overs, join moderated live chat, and compete on the leaderboard. Public accounts are always assigned the FAN role."
              : "Use your registered email to submit predictions and join fan chat."}
          </p>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
          {isSignup && (
            <div>
              <label
                htmlFor="auth-name"
                className="mb-1.5 block text-xs font-medium text-[#c5ced7]"
              >
                Display name
              </label>
              <input
                id="auth-name"
                name="name"
                type="text"
                autoComplete="name"
                required
                maxLength={120}
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Rohit Fan"
                className="h-10 w-full rounded-md border border-[#2a333d] bg-[#0c0f12] px-3 text-sm text-white placeholder:text-[#66717d] focus:border-emerald-500 focus:outline-none"
              />
            </div>
          )}

          <div>
            <label
              htmlFor="auth-email"
              className="mb-1.5 block text-xs font-medium text-[#c5ced7]"
            >
              Email address
            </label>
            <input
              id="auth-email"
              name="email"
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="fan@example.com"
              className="h-10 w-full rounded-md border border-[#2a333d] bg-[#0c0f12] px-3 text-sm text-white placeholder:text-[#66717d] focus:border-emerald-500 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="auth-password"
              className="mb-1.5 block text-xs font-medium text-[#c5ced7]"
            >
              Password
            </label>
            <input
              id="auth-password"
              name="password"
              type="password"
              autoComplete={isSignup ? "new-password" : "current-password"}
              required
              minLength={isSignup ? 8 : undefined}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder={isSignup ? "At least 8 characters" : "Enter password"}
              className="h-10 w-full rounded-md border border-[#2a333d] bg-[#0c0f12] px-3 text-sm text-white placeholder:text-[#66717d] focus:border-emerald-500 focus:outline-none"
            />
          </div>

          {error && (
            <p
              role="alert"
              className="flex items-start gap-2 rounded-md border border-rose-500/40 bg-rose-950/30 px-3 py-2 text-xs text-rose-200"
            >
              <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-400" aria-hidden="true" />
              <span>{error}</span>
            </p>
          )}

          <button
            type="submit"
            disabled={submitting}
            className="inline-flex h-10 w-full items-center justify-center gap-2 rounded-md bg-emerald-600 text-sm font-semibold text-white transition-colors hover:bg-emerald-500 disabled:opacity-60"
          >
            {submitting && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
            {isSignup ? "Create account" : "Sign in"}
          </button>
        </form>

        <p className="mt-5 text-center text-xs text-[#9aa4af]">
          {isSignup ? (
            <>
              Already have an account?{" "}
              <Link href="/login" className="font-semibold text-emerald-400 hover:underline">
                Log in
              </Link>
            </>
          ) : (
            <>
              New to Krikbuzz Live?{" "}
              <Link href="/signup" className="font-semibold text-emerald-400 hover:underline">
                Create an account
              </Link>
            </>
          )}
        </p>
      </div>
    </div>
  );
}
