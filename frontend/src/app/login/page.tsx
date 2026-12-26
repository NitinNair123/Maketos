"use client";

import { FormEvent, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { fetchCurrentUser, loginDemoUser, loginUser } from "@/lib/api";

export default function LoginPage() {
  const router = useRouter();
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [demoLoading, setDemoLoading] = useState(false);
  const [checkingSession, setCheckingSession] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    fetchCurrentUser()
      .then(() => {
        if (active) router.replace("/");
      })
      .catch(() => {
        if (active) setCheckingSession(false);
      });
    return () => {
      active = false;
    };
  }, [router]);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!identifier.trim() || !password) {
      setErrorMsg("Enter your username or email and password.");
      return;
    }
    setSubmitting(true);
    setErrorMsg(null);
    try {
      await loginUser(identifier.trim(), password);
      router.replace("/");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not sign in. Please retry.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDemoLogin() {
    setDemoLoading(true);
    setErrorMsg(null);
    try {
      await loginDemoUser();
      router.replace("/");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Demo login unavailable right now.");
    } finally {
      setDemoLoading(false);
    }
  }

  return (
    <div className="relative flex min-h-screen items-center justify-center overflow-hidden px-4 py-10 text-sky-50">
      <div className="relative z-10 w-full max-w-md space-y-6">
        <div className="animate-scale-in flex flex-col items-center text-center">
          <div className="mb-3 flex h-12 w-12 items-center justify-center gap-0.5 rounded-2xl bg-gradient-to-br from-sky-300 via-sky-400 to-blue-500 shadow-[0_0_28px_rgba(56,189,248,0.5)] ring-1 ring-white/40">
            {[0, 120, 240, 80, 180].map((delay, i) => (
              <span
                key={i}
                style={{ animationDelay: `${delay}ms` }}
                className={`animate-wave-bar w-0.5 rounded-full bg-white ${
                  i === 2 ? "h-5" : i === 1 || i === 3 ? "h-3.5" : "h-2"
                }`}
                aria-hidden="true"
              />
            ))}
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-white">
            Sign in to <span className="text-gradient-animated">PitchCraft</span>
          </h1>
          <p className="mt-1 text-sm text-sky-100/75">
            AI Voice Sales Simulator · Powered by Sarvam AI
          </p>
        </div>

        {/* Concise 3-Bullet Value & Sarvam AI Stack Card */}
        <div className="glass-panel animate-fade-up stagger-1 rounded-2xl p-4">
          <div className="mb-2 flex items-center justify-between gap-2">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-sky-200">
              Sarvam AI Stack · 11 Active
            </span>
            <span className="rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
              v2.4
            </span>
          </div>
          <ul className="space-y-1.5 text-xs text-zinc-300">
            <li className="flex items-start gap-2">
              <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-sky-300" />
              <span>
                <strong className="text-white">11 Sarvam AI Products:</strong> 105B LLM, Token Factory, Prism System-1, Saaras v4, Bulbul TTS, Mayura v1, Document AI, Dictate, Voice Agents, Content Studio &amp; Cowork.
              </span>
            </li>
            <li className="flex items-start gap-2">
              <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-400" />
              <span>
                <strong className="text-white">10 Official Indian Languages + Hinglish &amp; English:</strong> 12 voice modes &amp; native coaching debriefs.
              </span>
            </li>
            <li className="flex items-start gap-2">
              <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-sky-400" />
              <span>
                <strong className="text-white">Behind-the-Curtain Psychology &amp; RAG Verification:</strong> Hidden budgets, bluffs, SPIN/MEDDIC/BATNA scorecard &amp; live doc checks.
              </span>
            </li>
          </ul>
        </div>

        <form
          onSubmit={handleSubmit}
          className="glass-panel animate-fade-up stagger-2 rounded-2xl p-6"
        >
          {checkingSession ? (
            <p className="py-6 text-center text-sm text-zinc-400">Checking session…</p>
          ) : (
            <div className="space-y-4">
              {errorMsg && (
                <div
                  role="alert"
                  className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-sm text-rose-200"
                >
                  {errorMsg}
                </div>
              )}

              {/* Prominent 1-Click Judge / Guest Demo Launcher */}
              <div className="rounded-xl border border-emerald-500/35 bg-emerald-500/[0.08] p-3">
                <div className="mb-2 flex items-center justify-between gap-2 text-[11px]">
                  <span className="font-semibold text-emerald-300">Instant Guest Access</span>
                  <span className="rounded-md bg-emerald-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-200">
                    No Password Needed
                  </span>
                </div>
                <button
                  type="button"
                  disabled={submitting || demoLoading}
                  onClick={() => void handleDemoLogin()}
                  className="btn-shimmer w-full rounded-xl bg-gradient-to-r from-sky-300 via-cyan-300 to-teal-300 px-4 py-2.5 text-sm font-bold text-slate-950 shadow-[0_8px_28px_-6px_rgba(56,189,248,0.55)] ring-1 ring-white/40 transition hover:brightness-105 disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {demoLoading ? "Opening demo…" : "Try Demo Account (1-Click Guest)"}
                </button>
              </div>

              <div className="relative py-1">
                <div className="absolute inset-0 flex items-center">
                  <div className="w-full border-t border-sky-200/[0.18]" />
                </div>
                <div className="relative flex justify-center text-[10px] uppercase tracking-wider">
                  <span className="bg-[#082342]/70 px-2 text-zinc-500">or sign in with credentials</span>
                </div>
              </div>

              <div>
                <label htmlFor="identifier" className="mb-1.5 block text-xs font-medium text-zinc-300">
                  Username or Email
                </label>
                <input
                  id="identifier"
                  type="text"
                  autoComplete="username"
                  autoFocus
                  value={identifier}
                  onChange={(e) => setIdentifier(e.target.value)}
                  placeholder="admin or demo"
                  className="w-full rounded-xl border border-sky-200/[0.22] bg-zinc-900/90 px-3.5 py-2.5 text-sm text-white placeholder-zinc-500 outline-none transition focus:border-sky-300/60 focus:ring-2 focus:ring-sky-300/20"
                />
              </div>

              <div>
                <label htmlFor="password" className="mb-1.5 block text-xs font-medium text-zinc-300">
                  Password
                </label>
                <div className="relative">
                  <input
                    id="password"
                    type={showPassword ? "text" : "password"}
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Enter password"
                    className="w-full rounded-xl border border-sky-200/[0.22] bg-zinc-900/90 px-3.5 py-2.5 pr-16 text-sm text-white placeholder-zinc-500 outline-none transition focus:border-sky-300/60 focus:ring-2 focus:ring-sky-300/20"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-md px-2 py-1 text-[11px] font-medium text-zinc-400 hover:bg-white/[0.06] hover:text-zinc-200"
                  >
                    {showPassword ? "Hide" : "Show"}
                  </button>
                </div>
              </div>

              <button
                type="submit"
                disabled={submitting || demoLoading}
                className="w-full rounded-xl bg-sky-500 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-sky-400 disabled:cursor-not-allowed disabled:opacity-60"
              >
                {submitting ? "Signing in…" : "Sign in"}
              </button>
            </div>
          )}
        </form>

        <div className="grid gap-3 sm:grid-cols-2">
          <div className="rounded-xl border border-sky-200/[0.16] bg-white/[0.02] p-3.5">
            <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-emerald-300">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
              Admin · Full API Access
            </div>
            <p className="text-[11px] leading-relaxed text-zinc-400">
              Unrestricted calls, turns, voice APIs, and account management dashboard.
            </p>
          </div>
          <div className="rounded-xl border border-sky-200/[0.16] bg-white/[0.02] p-3.5">
            <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-amber-300">
              <span className="h-1.5 w-1.5 rounded-full bg-amber-400" />
              Limited Access
            </div>
            <p className="text-[11px] leading-relaxed text-zinc-400">
              Server-enforced daily caps on calls, turns, voice characters, and custom products.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
