"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  AuthUser,
  createAdminUser,
  fetchAdminUsers,
  fetchCurrentUser,
  logoutUser,
  updateAdminUser,
} from "@/lib/api";
import { Hero3DOrb } from "@/components/Hero3DOrb";

export default function AdminPage() {
  const router = useRouter();
  const [me, setMe] = useState<AuthUser | null>(null);
  const [users, setUsers] = useState<AuthUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Create form state
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<"limited" | "admin">("limited");
  const [sessionLimit, setSessionLimit] = useState("3");
  const [turnLimit, setTurnLimit] = useState("20");
  const [ttsLimit, setTtsLimit] = useState("3000");
  const [creating, setCreating] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const current = await fetchCurrentUser();
      if (!current.permissions.can_access_admin) {
        router.replace("/");
        return;
      }
      setMe(current);
      const data = await fetchAdminUsers();
      setUsers(data.users);
    } catch (err) {
      const status = (err as { status?: number })?.status;
      if (status === 401) {
        router.replace("/login");
        return;
      }
      setErrorMsg(err instanceof Error ? err.message : "Failed to load admin console.");
    } finally {
      setLoading(false);
    }
  }, [router]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  async function handleCreateUser(e: FormEvent) {
    e.preventDefault();
    setCreating(true);
    setErrorMsg(null);
    setNotice(null);
    try {
      await createAdminUser({
        username: username.trim(),
        email: email.trim(),
        display_name: displayName.trim() || username.trim(),
        password,
        role,
        daily_session_limit: role === "limited" ? Number(sessionLimit || 3) : null,
        daily_turn_limit: role === "limited" ? Number(turnLimit || 20) : null,
        daily_tts_char_limit: role === "limited" ? Number(ttsLimit || 3000) : null,
      });
      setUsername("");
      setEmail("");
      setDisplayName("");
      setPassword("");
      setNotice("Account created.");
      const data = await fetchAdminUsers();
      setUsers(data.users);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not create account.");
    } finally {
      setCreating(false);
    }
  }

  async function toggleActive(target: AuthUser) {
    setErrorMsg(null);
    setNotice(null);
    try {
      await updateAdminUser(target.id, { is_active: !target.is_active });
      setNotice(`${target.display_name} is now ${!target.is_active ? "active" : "disabled"}.`);
      const data = await fetchAdminUsers();
      setUsers(data.users);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to update account.");
    }
  }

  async function handleSignOut() {
    await logoutUser();
    router.replace("/login");
  }

  return (
    <div className="min-h-screen bg-[#071f3b]/65 text-zinc-100">
      <nav className="sticky top-0 z-20 border-b border-sky-200/[0.15] bg-[#071f3b]/65/85 backdrop-blur-xl">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-5 py-3.5">
          <div className="flex items-center gap-3">
            <Link href="/" className="text-sm font-bold tracking-tight text-white hover:text-sky-200">
              PitchCraft
            </Link>
            <span className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-emerald-300">
              Admin Console
            </span>
          </div>
          <div className="flex items-center gap-2.5 text-xs">
            <div className="glass-dock">
              <Link
                href="/"
                className="rounded-full px-3.5 py-1.5 font-medium text-sky-50 transition hover:bg-white/15 hover:text-white"
              >
                Back to Studio
              </Link>
            </div>
            <button
              type="button"
              onClick={handleSignOut}
              className="btn-glass rounded-full px-3.5 py-1.5 font-medium"
            >
              Sign out
            </button>
          </div>
        </div>
      </nav>

      <main className="mx-auto max-w-6xl space-y-6 px-5 py-8">
        <section className="glass-panel animate-fade-up flex flex-wrap items-center justify-between gap-4 rounded-3xl p-6">
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-white">Accounts &amp; API Access</h1>
            <p className="mt-1 text-sm text-sky-100/75">
              Manage Admin (full API access) and Limited (quota-protected) accounts.
            </p>
          </div>
          <Hero3DOrb size={72} active tone="emerald" />
        </section>

        {errorMsg && (
          <div role="alert" className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
            {errorMsg}
          </div>
        )}
        {notice && (
          <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-200">
            {notice}
          </div>
        )}

        <section className="glass-panel overflow-x-auto rounded-2xl">
          <table className="w-full min-w-[720px] text-left text-sm">
            <thead className="border-b border-sky-200/[0.15] text-[11px] uppercase tracking-wider text-zinc-400">
              <tr>
                <th className="px-4 py-3 font-medium">Account</th>
                <th className="px-4 py-3 font-medium">Access Tier</th>
                <th className="px-4 py-3 font-medium">Status</th>
                <th className="px-4 py-3 font-medium">Sarvam Credits</th>
                <th className="px-4 py-3 font-medium">Usage Today (Calls / Turns / TTS)</th>
                <th className="px-4 py-3 font-medium text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.05]">
              {loading ? (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-zinc-400">
                    Loading accounts…
                  </td>
                </tr>
              ) : (
                users.map((u) => {
                  const isFull = u.access_tier === "full";
                  const usage = u.quotas.usage;
                  return (
                    <tr key={u.id} className="hover:bg-white/[0.02]">
                      <td className="px-4 py-3">
                        <div className="font-medium text-white">{u.display_name}</div>
                        <div className="font-mono text-[11px] text-zinc-400">
                          {u.username || "—"} · {u.email || "—"}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <span
                          className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${
                            isFull
                              ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                              : "border-amber-500/30 bg-amber-500/10 text-amber-300"
                          }`}
                        >
                          {isFull ? "Admin · Full API" : "Limited Access"}
                        </span>
                      </td>
                      <td className="px-4 py-3">
                        <span className={u.is_active ? "text-emerald-300" : "text-rose-300"}>
                          {u.is_active ? "Active" : "Locked"}
                        </span>
                      </td>
                      <td className="px-4 py-3 font-mono text-xs text-zinc-300">
                        {(usage?.sarvam_credits_used ?? 0).toFixed(2)}
                        {isFull || u.quotas.sarvam_credit_limit == null
                          ? " cr"
                          : ` / ${u.quotas.sarvam_credit_limit} cr`}
                      </td>
                      <td className="px-4 py-3 font-mono text-xs text-zinc-300">
                        {usage?.sessions_today ?? 0}
                        {isFull ? "" : `/${u.quotas.daily_session_limit ?? 0}`} ·{" "}
                        {usage?.turns_today ?? 0}
                        {isFull ? "" : `/${u.quotas.daily_turn_limit ?? 0}`} ·{" "}
                        {(usage?.tts_chars_today ?? 0).toLocaleString()}
                        {isFull ? "" : `/${(u.quotas.daily_tts_char_limit ?? 0).toLocaleString()}`}
                      </td>
                      <td className="px-4 py-3 text-right">
                        {me?.id !== u.id ? (
                          <button
                            type="button"
                            onClick={() => void toggleActive(u)}
                            className="rounded-lg border border-sky-200/[0.22] px-2.5 py-1 text-xs text-zinc-300 hover:bg-white/[0.06] hover:text-white"
                          >
                            {u.is_active ? "Disable" : "Enable & Reset"}
                          </button>
                        ) : (
                          <span className="text-xs text-zinc-500">You</span>
                        )}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </section>

        <section className="glass-panel rounded-2xl p-5">
          <h2 className="mb-4 text-sm font-semibold text-white">Create Account</h2>
          <form onSubmit={handleCreateUser} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <input
              required
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="Username (e.g. tester1)"
              className="rounded-xl border border-sky-200/[0.22] bg-zinc-900 px-3 py-2 text-sm text-white placeholder-zinc-500 outline-none focus:border-sky-300/60"
            />
            <input
              required
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="Email"
              className="rounded-xl border border-sky-200/[0.22] bg-zinc-900 px-3 py-2 text-sm text-white placeholder-zinc-500 outline-none focus:border-sky-300/60"
            />
            <input
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              placeholder="Display name"
              className="rounded-xl border border-sky-200/[0.22] bg-zinc-900 px-3 py-2 text-sm text-white placeholder-zinc-500 outline-none focus:border-sky-300/60"
            />
            <input
              required
              type="password"
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Password (min 8 chars)"
              className="rounded-xl border border-sky-200/[0.22] bg-zinc-900 px-3 py-2 text-sm text-white placeholder-zinc-500 outline-none focus:border-sky-300/60"
            />
            <select
              value={role}
              onChange={(e) => setRole(e.target.value as "limited" | "admin")}
              className="rounded-xl border border-sky-200/[0.22] bg-zinc-900 px-3 py-2 text-sm text-white outline-none focus:border-sky-300/60"
            >
              <option value="limited">Limited Access (Quota-Protected)</option>
              <option value="admin">Admin (Full API Access)</option>
            </select>
            {role === "limited" && (
              <div className="grid grid-cols-3 gap-2">
                <input
                  type="number"
                  min={0}
                  value={sessionLimit}
                  onChange={(e) => setSessionLimit(e.target.value)}
                  title="Daily calls limit"
                  placeholder="Calls"
                  className="rounded-xl border border-sky-200/[0.22] bg-zinc-900 px-2.5 py-2 text-sm text-white outline-none focus:border-sky-300/60"
                />
                <input
                  type="number"
                  min={0}
                  value={turnLimit}
                  onChange={(e) => setTurnLimit(e.target.value)}
                  title="Daily turns limit"
                  placeholder="Turns"
                  className="rounded-xl border border-sky-200/[0.22] bg-zinc-900 px-2.5 py-2 text-sm text-white outline-none focus:border-sky-300/60"
                />
                <input
                  type="number"
                  min={0}
                  value={ttsLimit}
                  onChange={(e) => setTtsLimit(e.target.value)}
                  title="Daily TTS chars limit"
                  placeholder="TTS"
                  className="rounded-xl border border-sky-200/[0.22] bg-zinc-900 px-2.5 py-2 text-sm text-white outline-none focus:border-sky-300/60"
                />
              </div>
            )}
            <div className="sm:col-span-2 lg:col-span-3">
              <button
                type="submit"
                disabled={creating}
                className="btn-primary btn-shimmer rounded-full px-5 py-2.5 text-sm disabled:opacity-60"
              >
                {creating ? "Creating…" : "Create Account"}
              </button>
            </div>
          </form>
        </section>
      </main>
    </div>
  );
}
