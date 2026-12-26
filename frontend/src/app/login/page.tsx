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
    <div className="relative flex min-h-screen items-center justify-center overflow-hidden px-4 py-10 text-slate-900">
      <div className="relative z-10 w-full max-w-md space-y-6">
        <div className="animate-scale-in flex flex-col items-center text-center">
          <div className="mb-3 flex h-12 w-12 items-center justify-center gap-0.5 rounded-2xl bg-slate-900 text-white shadow-sm ring-1 ring-slate-900/10">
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
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Sign in to <span className="text-sky-600">PitchCraft</span>
          </h1>
          <p className="mt-1 text-sm text-slate-500">
            AI Voice Sales Simulator · Powered by Sarvam AI
          </p>
        </div>

        {/* Concise 3-Bullet Value & Sarvam AI Stack Card */}
        <div className="animate-fade-up stagger-1 rounded-2xl border border-slate-200/90 bg-white p-4 shadow-sm">
          <div className="mb-2 flex items-center justify-between gap-2">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Sarvam AI Stack · 11 Active
            </span>
            <span className="rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700">
              v2.4
            </span>
          </div>
          <ul className="space-y-1.5 text-xs text-slate-600">
            <li className="flex items-start gap-2">
              <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-sky-500" />
              <span>
                <strong className="text-slate-900">11 Sarvam AI Products:</strong> 105B LLM, Token Factory, Prism System-1, Saaras v4, Bulbul TTS, Mayura v1, Document AI, Dictate, Voice Agents, Content Studio &amp; Cowork.
              </span>
            </li>
            <li className="flex items-start gap-2">
              <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-500" />
              <span>
                <strong className="text-slate-900">10 Official Indian Languages + Hinglish &amp; English:</strong> 12 voice modes &amp; native coaching debriefs.
              </span>
            </li>
            <li className="flex items-start gap-2">
              <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-indigo-500" />
              <span>
                <strong className="text-slate-900">Behind-the-Curtain Psychology &amp; RAG Verification:</strong> Hidden budgets, bluffs, SPIN/MEDDIC/BATNA scorecard &amp; live doc checks.
              </span>
            </li>
          </ul>
        </div>

        <form
          onSubmit={handleSubmit}
          className="animate-fade-up stagger-2 rounded-2xl border border-slate-200/90 bg-white p-6 shadow-sm"
        >
          {checkingSession ? (
            <p className="py-6 text-center text-sm text-slate-500">Checking session…</p>
          ) : (
            <div className="space-y-4">
              {errorMsg && (
                <div
                  role="alert"
                  className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-sm text-rose-700"
                >
                  {errorMsg}
                </div>
              )}

              {/* Prominent 1-Click Judge / Guest Demo Launcher */}
              <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-3">
                <div className="mb-2 flex items-center justify-between gap-2 text-[11px]">
                  <span className="font-semibold text-emerald-800">Instant Guest Access</span>
                  <span className="rounded-md border border-emerald-200 bg-white px-1.5 py-0.5 text-[10px] font-semibold text-emerald-700">
                    No Password Needed
                  </span>
                </div>
                <button
                  type="button"
                  disabled={submitting || demoLoading}
                  onClick={() => void handleDemoLogin()}
                  className="w-full rounded-xl bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {demoLoading ? "Opening demo…" : "Try Demo Account (1-Click Guest)"}
                </button>
              </div>

              <div className="relative py-1">
                <div className="absolute inset-0 flex items-center">
                  <div className="w-full border-t border-slate-200" />
                </div>
                <div className="relative flex justify-center text-[10px] uppercase tracking-wider">
                  <span className="bg-white px-2 text-slate-400">or sign in with credentials</span>
                </div>
              </div>

              <div>
                <label htmlFor="identifier" className="mb-1.5 block text-xs font-medium text-slate-700">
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
                  className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 outline-none transition focus:border-sky-500 focus:ring-2 focus:ring-sky-500/20"
                />
              </div>

              <div>
                <label htmlFor="password" className="mb-1.5 block text-xs font-medium text-slate-700">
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
                    className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 pr-16 text-sm text-slate-900 placeholder:text-slate-400 outline-none transition focus:border-sky-500 focus:ring-2 focus:ring-sky-500/20"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-md px-2 py-1 text-[11px] font-medium text-slate-500 transition hover:bg-slate-100 hover:text-slate-800"
                  >
                    {showPassword ? "Hide" : "Show"}
                  </button>
                </div>
              </div>

              <button
                type="submit"
                disabled={submitting || demoLoading}
                className="w-full rounded-xl bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-60"
              >
                {submitting ? "Signing in…" : "Sign in"}
              </button>
            </div>
          )}
        </form>

        <div className="grid gap-3 sm:grid-cols-2">
          <div className="rounded-xl border border-slate-200/90 bg-white p-3.5 shadow-sm">
            <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-emerald-700">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
              Admin · Full API Access
            </div>
            <p className="text-[11px] leading-relaxed text-slate-600">
              Unrestricted calls, turns, voice APIs, and account management dashboard.
            </p>
          </div>
          <div className="rounded-xl border border-slate-200/90 bg-white p-3.5 shadow-sm">
            <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-amber-800">
              <span className="h-1.5 w-1.5 rounded-full bg-amber-500" />
              Limited Access
            </div>
            <p className="text-[11px] leading-relaxed text-slate-600">
              Server-enforced daily caps on calls, turns, voice characters, and custom products.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
