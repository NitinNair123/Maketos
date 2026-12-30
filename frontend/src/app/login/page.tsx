"use client";

import { FormEvent, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { fetchCurrentUser, loginUser } from "@/lib/api";
import { Hero3DOrb } from "@/components/Hero3DOrb";

export default function LoginPage() {
  const router = useRouter();
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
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
              PitchCraft <span className="text-gradient-animated">3.0</span>
            </h1>
            <p className="mt-3 font-mono text-xs uppercase tracking-[0.22em] text-emerald-300">Private practice lab</p>
            <p className="mt-4 max-w-sm text-sm leading-relaxed text-slate-300">
              Rehearse the conversation. See what the buyer understood. Try a different approach.
            </p>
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

              <h2 className="text-xl font-semibold">Sign in to the lab</h2>
              <p className="text-sm text-slate-300">Use your separate lab account. Only use fictional training data here.</p>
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
                  placeholder="Lab username"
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
                disabled={submitting}
                className="btn-glass w-full rounded-xl px-4 py-2.5 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-60"
              >
                {submitting ? "Signing in…" : "Sign in"}
              </button>
            </div>
          )}
        </form>

        </div>
      </div>
    </div>
  );
}
