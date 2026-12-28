"use client";

import { FormEvent, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { fetchCurrentUser, loginDemoUser, loginUser } from "@/lib/api";
import { Hero3DOrb } from "@/components/Hero3DOrb";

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
    <div className="relative flex min-h-screen items-center justify-center overflow-hidden px-5 py-12 text-slate-100">
      <div className="relative z-10 grid w-full max-w-4xl items-center gap-8 lg:grid-cols-12">
        {/* Left: Cinematic 3D Orb & Value Proposition */}
        <div className="animate-fade-up space-y-5 text-center lg:col-span-6 lg:text-left">
          <div className="flex justify-center lg:justify-start">
            <Hero3DOrb size={172} active tone="sky" />
          </div>
          <div>
            <h1 className="text-3xl font-bold tracking-tight text-white sm:text-4xl">
              Sign in to <span className="text-gradient-animated">PitchCraft</span>
            </h1>
            <p className="mt-2 text-sm leading-relaxed text-sky-100/80">
              3D Voice AI Sales Simulator with Sarvam AI across 10 Indian languages + Hinglish &amp; English.
            </p>
          </div>

          <div className="glass-panel rounded-2xl p-4 text-left">
            <div className="mb-2 flex items-center justify-between gap-2">
              <span className="text-xs font-semibold uppercase tracking-wider text-sky-200">
                Sarvam AI Stack · 11 Integrations
              </span>
              <span className="rounded-full border border-emerald-400/35 bg-emerald-500/15 px-2 py-0.5 text-[11px] font-semibold text-emerald-200">
                v2.4
              </span>
            </div>
            <ul className="space-y-1.5 text-xs text-slate-200">
              <li className="flex items-start gap-2">
                <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-sky-300" />
                <span><strong className="text-white">Voice &amp; Reasoning:</strong> 105B LLM, Token Factory, Prism, Saaras v4, Bulbul &amp; Mayura v1.</span>
              </li>
              <li className="flex items-start gap-2">
                <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-300" />
                <span><strong className="text-white">Automation:</strong> Document AI, Dictate, Voice Agents, Content Studio &amp; Cowork.</span>
              </li>
            </ul>
          </div>
        </div>

        {/* Right: Translucent Glass Sign-In Card */}
        <div className="space-y-4 lg:col-span-6">
          <form
            onSubmit={handleSubmit}
            className="workspace-intro glass-panel animate-fade-up stagger-1 rounded-3xl p-6 sm:p-7"
          >
          {checkingSession ? (
            <p className="py-6 text-center text-sm text-slate-300">Checking session…</p>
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
              <div className="rounded-xl border border-white/25 bg-white/[0.06] p-3.5">
                <div className="mb-2 flex items-center justify-between gap-2 text-[11px]">
                  <span className="font-semibold text-white">Instant Guest Access</span>
                  <span className="rounded-md border border-sky-200/30 bg-sky-300/15 px-1.5 py-0.5 text-[10px] font-semibold text-sky-100">
                    No Password Needed
                  </span>
                </div>
                <button
                  type="button"
                  disabled={submitting || demoLoading}
                  onClick={() => void handleDemoLogin()}
                  className="btn-primary btn-shimmer w-full rounded-xl px-4 py-2.5 text-sm disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {demoLoading ? "Opening demo…" : "Try Demo Account (1-Click Guest)"}
                </button>
              </div>

              <div className="relative py-1">
                <div className="absolute inset-0 flex items-center">
                  <div className="w-full border-t border-slate-400/20" />
                </div>
                <div className="relative flex justify-center text-[11px] uppercase tracking-wider">
                  <span className="rounded-md bg-[#0b1629] px-2.5 py-0.5 text-slate-300">or sign in with credentials</span>
                </div>
              </div>

              <div>
                <label htmlFor="identifier" className="mb-1.5 block text-xs font-medium text-slate-200">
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
                  className="input-field w-full rounded-xl px-3.5 py-2.5 text-sm"
                />
              </div>

              <div>
                <label htmlFor="password" className="mb-1.5 block text-xs font-medium text-slate-200">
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
                    className="input-field w-full rounded-xl px-3.5 py-2.5 pr-16 text-sm"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-md px-2 py-1 text-xs font-medium text-slate-300 hover:bg-white/10 hover:text-white"
                  >
                    {showPassword ? "Hide" : "Show"}
                  </button>
                </div>
              </div>

              <button
                type="submit"
                disabled={submitting || demoLoading}
                className="btn-glass w-full rounded-xl px-4 py-2.5 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-60"
              >
                {submitting ? "Signing in…" : "Sign in"}
              </button>
            </div>
          )}
        </form>

        <div className="grid gap-3 sm:grid-cols-2">
          <div className="surface-recessed rounded-xl p-3.5">
            <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-emerald-200">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-300" />
              Admin · Full API
            </div>
            <p className="text-xs leading-relaxed text-slate-300">
              Unrestricted calls, voice APIs &amp; user controls.
            </p>
          </div>
          <div className="surface-recessed rounded-xl p-3.5">
            <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-amber-200">
              <span className="h-1.5 w-1.5 rounded-full bg-amber-300" />
              Guest Access
            </div>
            <p className="text-xs leading-relaxed text-slate-300">
              Quota-protected demo with 1-click sign-in.
            </p>
          </div>
        </div>
        </div>
      </div>
    </div>
  );
}
