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
    <div className="min-h-screen text-slate-900">
      <nav className="sticky top-0 z-20 border-b border-slate-200 bg-white/85 backdrop-blur-md">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-5 py-3.5">
          <div className="flex items-center gap-3">
            <Link href="/" className="text-sm font-bold tracking-tight text-slate-900 hover:text-sky-700">
              PitchCraft
            </Link>
            <span className="rounded-md border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-emerald-700">
              Admin Console
            </span>
          </div>
          <div className="flex items-center gap-2 text-xs">
            <Link
              href="/"
              className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 font-medium text-slate-700 transition hover:bg-slate-50 hover:text-slate-900"
            >
              Back to Studio
            </Link>
            <button
              type="button"
              onClick={handleSignOut}
              className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 font-medium text-slate-700 transition hover:bg-slate-50 hover:text-slate-900"
            >
              Sign out
            </button>
          </div>
        </div>
      </nav>

      <main className="mx-auto max-w-6xl space-y-6 px-5 py-8">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Accounts &amp; API Access</h1>
          <p className="mt-1 text-sm text-slate-500">
            Manage Admin (full API access) and Limited (quota-protected) accounts.
          </p>
        </div>

        {errorMsg && (
          <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
            {errorMsg}
          </div>
        )}
        {notice && (
          <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-700">
            {notice}
          </div>
        )}

        <section className="overflow-x-auto rounded-2xl border border-slate-200/90 bg-white shadow-sm">
          <table className="w-full min-w-[720px] text-left text-sm">
            <thead className="border-b border-slate-200 bg-slate-50/80 text-[11px] uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-4 py-3 font-medium">Account</th>
                <th className="px-4 py-3 font-medium">Access Tier</th>
                <th className="px-4 py-3 font-medium">Status</th>
                <th className="px-4 py-3 font-medium">Sarvam Credits</th>
                <th className="px-4 py-3 font-medium">Usage Today (Calls / Turns / TTS)</th>
                <th className="px-4 py-3 font-medium text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading ? (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-slate-500">
                    Loading accounts…
                  </td>
                </tr>
              ) : (
                users.map((u) => {
                  const isFull = u.access_tier === "full";
                  const usage = u.quotas.usage;
                  return (
                    <tr key={u.id} className="hover:bg-slate-50/70">
                      <td className="px-4 py-3">
                        <div className="font-medium text-slate-900">{u.display_name}</div>
                        <div className="font-mono text-[11px] text-slate-500">
                          {u.username || "—"} · {u.email || "—"}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <span
                          className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${
                            isFull
                              ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                              : "border-amber-200 bg-amber-50 text-amber-800"
                          }`}
                        >
                          {isFull ? "Admin · Full API" : "Limited Access"}
                        </span>
                      </td>
                      <td className="px-4 py-3">
                        <span className={u.is_active ? "font-medium text-emerald-700" : "font-medium text-rose-700"}>
                          {u.is_active ? "Active" : "Locked"}
                        </span>
                      </td>
                      <td className="px-4 py-3 font-mono text-xs tabular-nums text-slate-700">
                        {(usage?.sarvam_credits_used ?? 0).toFixed(2)}
                        {isFull || u.quotas.sarvam_credit_limit == null
                          ? " cr"
                          : ` / ${u.quotas.sarvam_credit_limit} cr`}
                      </td>
                      <td className="px-4 py-3 font-mono text-xs tabular-nums text-slate-700">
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
                            className={`rounded-lg border px-2.5 py-1 text-xs font-medium transition ${
                              u.is_active
                                ? "border-rose-200 bg-rose-50 text-rose-700 hover:bg-rose-100"
                                : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50 hover:text-slate-900"
                            }`}
                          >
                            {u.is_active ? "Disable" : "Enable & Reset"}
                          </button>
                        ) : (
                          <span className="text-xs text-slate-400">You</span>
                        )}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </section>

        <section className="rounded-2xl border border-slate-200/90 bg-white p-5 shadow-sm">
          <h2 className="mb-4 text-sm font-semibold text-slate-900">Create Account</h2>
          <form onSubmit={handleCreateUser} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <input
              required
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="Username (e.g. tester1)"
              className="rounded-xl border border-slate-300 bg-slate-50 px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 outline-none transition focus:border-sky-500 focus:bg-white focus:ring-2 focus:ring-sky-500/20"
            />
            <input
              required
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="Email"
              className="rounded-xl border border-slate-300 bg-slate-50 px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 outline-none transition focus:border-sky-500 focus:bg-white focus:ring-2 focus:ring-sky-500/20"
            />
            <input
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              placeholder="Display name"
              className="rounded-xl border border-slate-300 bg-slate-50 px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 outline-none transition focus:border-sky-500 focus:bg-white focus:ring-2 focus:ring-sky-500/20"
            />
            <input
              required
              type="password"
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Password (min 8 chars)"
              className="rounded-xl border border-slate-300 bg-slate-50 px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 outline-none transition focus:border-sky-500 focus:bg-white focus:ring-2 focus:ring-sky-500/20"
            />
            <select
              value={role}
              onChange={(e) => setRole(e.target.value as "limited" | "admin")}
              className="rounded-xl border border-slate-300 bg-slate-50 px-3 py-2 text-sm text-slate-900 outline-none transition focus:border-sky-500 focus:bg-white focus:ring-2 focus:ring-sky-500/20"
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
                  className="rounded-xl border border-slate-300 bg-slate-50 px-2.5 py-2 text-sm tabular-nums text-slate-900 placeholder:text-slate-400 outline-none transition focus:border-sky-500 focus:bg-white focus:ring-2 focus:ring-sky-500/20"
                />
                <input
                  type="number"
                  min={0}
                  value={turnLimit}
                  onChange={(e) => setTurnLimit(e.target.value)}
                  title="Daily turns limit"
                  placeholder="Turns"
                  className="rounded-xl border border-slate-300 bg-slate-50 px-2.5 py-2 text-sm tabular-nums text-slate-900 placeholder:text-slate-400 outline-none transition focus:border-sky-500 focus:bg-white focus:ring-2 focus:ring-sky-500/20"
                />
                <input
                  type="number"
                  min={0}
                  value={ttsLimit}
                  onChange={(e) => setTtsLimit(e.target.value)}
                  title="Daily TTS chars limit"
                  placeholder="TTS"
                  className="rounded-xl border border-slate-300 bg-slate-50 px-2.5 py-2 text-sm tabular-nums text-slate-900 placeholder:text-slate-400 outline-none transition focus:border-sky-500 focus:bg-white focus:ring-2 focus:ring-sky-500/20"
                />
              </div>
            )}
            <div className="sm:col-span-2 lg:col-span-3">
              <button
                type="submit"
                disabled={creating}
                className="rounded-xl bg-slate-900 px-4 py-2 text-sm font-semibold text-white shadow-sm transition hover:bg-slate-800 disabled:opacity-60"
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
