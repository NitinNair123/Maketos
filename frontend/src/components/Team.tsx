"use client";

import { useEffect, useMemo, useState } from "react";
import { Fluency, type FluencyReport } from "./Fluency";
import { API_BASE, apiFetch } from "@/lib/api";

type Person = { id: string; name: string; username: string; admin?: boolean };
type Note = { id: string; date: string; message: string; acknowledged: boolean };
type AssignedDrill = {
  skill: string;
  call_type: "cold_call" | "warm_inbound";
  difficulty: "easy" | "medium" | "hard";
  target_score: number;
  note?: string;
  assigned_by?: string;
  assigned_at?: string;
  completed?: boolean;
  completed_at?: string;
};
type RosterRow = Person & {
  calls_count: number;
  avg_method: number | null;
  latest_method: number | null;
  trend_delta: number | null;
  close_rate_pct: number;
  pending_notes: number;
  level: number;
  earned_points: number;
  active_card: string | null;
  weakest_skill: { name: string; score: number } | null;
  assigned_drill: AssignedDrill | null;
  last_call_date: string | null;
};
type Overview = {
  trainees: Person[];
  roster_summary?: RosterRow[];
  coach: Person | null;
  notes: Note[];
  assigned_drill?: AssignedDrill | null;
};
type Roster = { people: Person[]; links: Record<string, string> };
type Call = FluencyReport & {
  sections?: {
    tone?: string;
    tone_cue?: string;
    start_s?: number;
    end_s?: number;
    confidence?: number;
    modulation?: number;
    tip?: string;
  }[];
  date: string;
  kind: string;
  language?: string;
  difficulty?: string;
  channel_type?: string;
  combined_score?: number | null;
  flags?: string[];
  outcome: string;
  method: number | null;
  confidence: number | null;
  modulation: number | null;
  skills: Record<string, number>;
};
type Kpis = {
  total_calls: number;
  avg_method: number | null;
  best_method: number | null;
  close_rate_pct: number;
  followup_rate_pct: number;
  avg_confidence: number | null;
  avg_modulation: number | null;
  pending_notes: number;
  outcome_counts: Record<string, number>;
  language_counts: Record<string, number>;
};
type RewardsSnapshot = {
  level: number;
  earned: number;
  balance: number;
  active: string;
  needed: number;
  wins: Record<string, number>;
  cards: { key: string; title: string }[];
};
type Progress = {
  trainee: Person;
  calls: Call[];
  notes: Note[];
  kpis?: Kpis;
  recurring_flags?: { flag: string; count: number }[];
  rewards?: RewardsSnapshot;
  assigned_drill?: AssignedDrill | null;
};

async function team<T>(path: string, method = "GET", body?: object): Promise<T> {
  const result = await apiFetch(API_BASE + "/api/team" + path, {
    method,
    cache: "no-store",
    headers: { "Content-Type": "application/json" },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!result.ok) throw Error("Could not complete this action. Check the assignment and try again.");
  return result.json();
}

const panel = "glass-panel rounded-3xl p-5 sm:p-6";
const field = "input-field rounded-xl px-3 py-2.5 text-sm w-full min-w-0";
const button = "btn-primary rounded-xl px-4 py-2.5 text-sm disabled:opacity-50";
const ghostBtn = "btn-glass rounded-xl px-3 py-2 text-xs font-semibold disabled:opacity-50";

const FLAG_LABELS: Record<string, string> = {
  monologue_detected: "Long monologue",
  premature_discount: "Discounted too early",
  ignored_buyer_question: "Missed buyer question",
  missed_budget_probe: "Didn't probe budget",
  weak_value_anchoring: "Weak value proof",
  pushy_close: "Closed too fast",
};

function fmtLabel(val: string | undefined | null): string {
  return (val || "unknown").replaceAll("_", " ");
}

function outcomeTone(outcome: string): string {
  if (outcome === "purchased") return "border-emerald-400/35 bg-emerald-400/15 text-emerald-200";
  if (outcome === "deferred_followup") return "border-sky-400/35 bg-sky-400/15 text-sky-200";
  if (outcome === "hung_up" || outcome === "walked_away") return "border-amber-400/35 bg-amber-400/15 text-amber-200";
  return "border-white/15 bg-white/5 text-slate-200";
}

function csvCell(v: unknown): string {
  const s = String(v ?? "");
  return `"${s.replaceAll('"', '""')}"`;
}

export function Assignments({ version }: { version: string }) {
  const [roster, setRoster] = useState<Roster>();
  const [trainee, setTrainee] = useState("");
  const [coach, setCoach] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let active = true;
    team<Roster>("/assignments")
      .then((data) => {
        if (active) {
          setRoster(data);
          setTrainee("");
          setCoach("");
        }
      })
      .catch(() => setMessage("Could not load coaching accounts."));
    return () => {
      active = false;
    };
  }, [version]);
  return (
    <section className={panel}>
      <h2 className="text-lg font-bold">Senior coaching</h2>
      <p className="mt-1 mb-4 text-sm text-slate-300">
        Assign one supervisor per trainee. Supervisors can review recent scores, assign drills, and send private coaching notes without accessing raw transcripts or recordings.
      </p>
      <form
        className="grid items-end gap-3 sm:grid-cols-[1fr_1fr_auto]"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setMessage("");
          try {
            await team("/assignments/" + trainee, "PUT", { coach_id: coach || null });
            setRoster((old) => old && { ...old, links: { ...old.links, [trainee]: coach } });
            setMessage(coach ? "Supervisor assigned." : "Access removed.");
          } catch {
            setMessage("Could not save. Check that both accounts are active and in the same organization.");
          } finally {
            setBusy(false);
          }
        }}
      >
        <label className="min-w-0 text-sm">
          Trainee
          <select
            className={field}
            required
            disabled={busy}
            value={trainee}
            onChange={(e) => {
              setTrainee(e.target.value);
              setCoach(roster?.links[e.target.value] || "");
              setMessage("");
            }}
          >
            <option value="">Choose trainee</option>
            {roster?.people
              .filter((p) => !p.admin)
              .map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} · {p.username}
                </option>
              ))}
          </select>
        </label>
        <label className="min-w-0 text-sm">
          Supervisor / Senior
          <select className={field} disabled={!trainee || busy} value={coach} onChange={(e) => setCoach(e.target.value)}>
            <option value="">No supervisor assigned</option>
            {roster?.people
              .filter((p) => p.id !== trainee)
              .map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} · {p.username}
                </option>
              ))}
          </select>
        </label>
        <button className={button} disabled={busy || !trainee}>
          Save assignment
        </button>
      </form>
      <p role="status" className="mt-2 text-sm text-teal-200">
        {message}
      </p>
      <a className="text-sm text-sky-200 underline" href="/team">
        Open supervisor dashboard
      </a>
    </section>
  );
}

function Notes({
  notes,
  ack,
  onDelete,
  busy,
}: {
  notes: Note[];
  ack?: (id: string) => void;
  onDelete?: (id: string) => void;
  busy?: boolean;
}) {
  if (!notes.length) return <p className="text-sm text-slate-400">No coaching notes match this filter yet.</p>;
  return (
    <div className="space-y-2">
      {notes.map((note) => (
        <div key={note.id} className="surface-recessed rounded-xl p-3">
          <p className="whitespace-pre-wrap break-words text-sm">{note.message}</p>
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-400">
            <span className="flex items-center gap-2">
              {note.date}
              <span
                className={
                  "rounded-full border px-2 py-0.5 " +
                  (note.acknowledged
                    ? "border-emerald-400/30 bg-emerald-400/10 text-emerald-200"
                    : "border-amber-400/30 bg-amber-400/10 text-amber-200")
                }
              >
                {note.acknowledged ? "Acknowledged" : "Pending"}
              </span>
            </span>
            <span className="flex items-center gap-2">
              {!note.acknowledged && ack && (
                <button className="btn-glass rounded-lg px-3 py-1.5" disabled={busy} onClick={() => ack(note.id)}>
                  Mark as read
                </button>
              )}
              {onDelete && (
                <button
                  type="button"
                  className="rounded-lg border border-rose-400/25 bg-rose-500/10 px-2.5 py-1 text-rose-200 hover:bg-rose-500/20 disabled:opacity-50"
                  disabled={busy}
                  onClick={() => onDelete(note.id)}
                >
                  Delete
                </button>
              )}
            </span>
          </div>
        </div>
      ))}
    </div>
  );
}

export function CoachingInbox() {
  const [data, setData] = useState<Overview>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    team<Overview>("")
      .then(setData)
      .catch(() => setError("Could not load coaching updates."));
  }, []);
  if (error) return <p role="alert">{error}</p>;
  if (!data || (!data.coach && !data.trainees.length && !data.assigned_drill)) return null;
  const unread = data.notes.filter((n) => !n.acknowledged).length;
  const drill = data.assigned_drill;
  return (
    <section className={panel + " mb-4 space-y-3"}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        {!!data.trainees.length && (
          <a className="inline-flex items-center gap-2 text-sm font-semibold text-teal-200 hover:text-teal-100" href="/team">
            Supervisor dashboard · {data.trainees.length} assigned →
          </a>
        )}
        {unread > 0 && (
          <span className="rounded-full border border-amber-400/35 bg-amber-400/15 px-2.5 py-0.5 text-xs font-semibold text-amber-200">
            {unread} unread note{unread > 1 ? "s" : ""}
          </span>
        )}
      </div>
      {drill && (
        <div className="surface-recessed flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-sky-300/25 p-3.5">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="font-semibold uppercase tracking-wide text-sky-200">Assigned Drill</span>
              <span className="rounded-full border border-white/15 bg-white/5 px-2 py-0.5 text-slate-200">
                {fmtLabel(drill.call_type)} · {drill.difficulty}
              </span>
              {drill.completed && (
                <span className="rounded-full border border-emerald-400/35 bg-emerald-400/15 px-2 py-0.5 text-emerald-200">
                  Completed
                </span>
              )}
            </div>
            <p className="mt-1 text-sm font-semibold text-white">
              {drill.skill} · Target {drill.target_score}+ / 100
            </p>
            {drill.note && <p className="mt-0.5 text-xs text-slate-300">{drill.note}</p>}
          </div>
          {!drill.completed && (
            <button
              type="button"
              disabled={busy}
              className={button}
              onClick={async () => {
                setBusy(true);
                try {
                  await team("/drill/complete", "POST");
                  setData(await team<Overview>(""));
                } catch {
                  setError("Could not update drill status.");
                } finally {
                  setBusy(false);
                }
              }}
            >
              Mark drill complete
            </button>
          )}
        </div>
      )}
      {data.coach && (
        <>
          <h2 className="text-sm font-semibold text-white">Coaching from {data.coach.name}</h2>
          {!data.notes.length && (
            <p className="text-sm text-slate-300">Your supervisor can review your scores. Suggestions will appear here.</p>
          )}
          <div className="max-h-56 overflow-y-auto">
            <Notes
              notes={data.notes}
              busy={busy}
              ack={async (id) => {
                setBusy(true);
                try {
                  await team("/acknowledge/" + id, "POST");
                  setData(await team<Overview>(""));
                } catch {
                  setError("Could not update suggestions. Reload to retry.");
                } finally {
                  setBusy(false);
                }
              }}
            />
          </div>
        </>
      )}
    </section>
  );
}

function Trend({ name, scores }: { name: string; scores: (number | null)[] }) {
  const values = scores.filter((s): s is number => typeof s === "number");
  const change = values.length > 1 ? values[0] - values[1] : null;
  return (
    <div className="surface-recessed rounded-xl p-3">
      <div className="text-xs text-slate-300">{name}</div>
      <div className="my-2 flex items-center gap-2 font-mono text-xl">
        {values[0] ?? "—"}
        {change !== null && (
          <span className={"text-xs " + (change < 0 ? "text-amber-200" : "text-teal-200")}>
            {change > 0 ? "+" : ""}
            {change} pts
          </span>
        )}
      </div>
      <div className="flex h-10 items-end gap-1">
        {values
          .slice()
          .reverse()
          .map((v, i) => (
            <div
              key={i}
              title={String(v)}
              className="max-w-6 flex-1 rounded-t bg-gradient-to-t from-sky-600 to-teal-300"
              style={{ height: Math.max(2, v) + "%" }}
            />
          ))}
      </div>
    </div>
  );
}

export function SeniorDashboard() {
  const [people, setPeople] = useState<Person[]>();
  const [rosterSummary, setRosterSummary] = useState<RosterRow[]>([]);
  const [search, setSearch] = useState("");
  const [id, setId] = useState("");
  const [progress, setProgress] = useState<Progress>();
  const [draft, setDraft] = useState("");
  const [noteFilter, setNoteFilter] = useState<"all" | "pending" | "ack">("all");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [filterKind, setFilterKind] = useState("");
  const [filterOutcome, setFilterOutcome] = useState("");
  const [filterLang, setFilterLang] = useState("");

  // Drill assignment state
  const [drillSkill, setDrillSkill] = useState("Discovery");
  const [drillType, setDrillType] = useState<"cold_call" | "warm_inbound">("cold_call");
  const [drillDiff, setDrillDiff] = useState<"easy" | "medium" | "hard">("medium");
  const [drillTarget, setDrillTarget] = useState(75);
  const [drillNote, setDrillNote] = useState("");

  async function loadOverview(preserveId?: string) {
    const data = await team<Overview>("");
    setPeople(data.trainees);
    setRosterSummary(data.roster_summary || []);
    setId((prev) => preserveId || prev || data.trainees[0]?.id || "");
  }

  useEffect(() => {
    loadOverview().catch(() => setError("Sign in to check your assignments."));
  }, []);

  useEffect(() => {
    if (!id) return;
    let active = true;
    team<Progress>("/progress/" + id)
      .then((data) => {
        if (!active) return;
        setProgress(data);
        if (data.assigned_drill) {
          setDrillSkill(data.assigned_drill.skill);
          setDrillType(data.assigned_drill.call_type);
          setDrillDiff(data.assigned_drill.difficulty);
          setDrillTarget(data.assigned_drill.target_score);
          setDrillNote(data.assigned_drill.note || "");
        } else {
          const weak = Object.entries(data.calls[0]?.skills || {}).sort((a, b) => a[1] - b[1])[0]?.[0];
          if (weak) setDrillSkill(weak);
          setDrillNote("");
        }
      })
      .catch(() => {
        if (active) setError("No access to this trainee. Reload your assignments.");
      });
    return () => {
      active = false;
    };
  }, [id]);

  const current = progress?.trainee.id === id ? progress : undefined;
  const languages = useMemo(
    () => Array.from(new Set((current?.calls || []).map((c) => c.language || "english"))).sort(),
    [current]
  );
  const filteredCalls = useMemo(
    () =>
      (current?.calls || []).filter(
        (c) =>
          (!filterKind || c.kind === filterKind) &&
          (!filterOutcome || c.outcome === filterOutcome) &&
          (!filterLang || (c.language || "english") === filterLang)
      ),
    [current, filterKind, filterOutcome, filterLang]
  );
  const skills = Object.entries(filteredCalls[0]?.skills || current?.calls[0]?.skills || {}).sort((a, b) => a[1] - b[1]);
  const topFlag = current?.recurring_flags?.[0];
  const visibleRoster = rosterSummary.filter((r) =>
    `${r.name} ${r.username}`.toLowerCase().includes(search.trim().toLowerCase())
  );
  const teamStats = useMemo(() => {
    const scored = rosterSummary.filter((r) => typeof r.avg_method === "number");
    const avg = scored.length ? (scored.reduce((s, r) => s + (r.avg_method || 0), 0) / scored.length).toFixed(1) : "—";
    const closeAvg = rosterSummary.length
      ? (rosterSummary.reduce((s, r) => s + r.close_rate_pct, 0) / rosterSummary.length).toFixed(0) + "%"
      : "—";
    const pending = rosterSummary.reduce((s, r) => s + r.pending_notes, 0);
    return { count: rosterSummary.length, avg, closeAvg, pending };
  }, [rosterSummary]);

  const filteredNotes = (current?.notes || []).filter((n) =>
    noteFilter === "all" ? true : noteFilter === "pending" ? !n.acknowledged : n.acknowledged
  );

  const quickTemplates = useMemo(() => {
    const list: string[] = [];
    if (skills[0]) {
      list.push(
        `Focus on ${skills[0][0]} next call — ask one open question before pitching and verify the buyer's exact priority.`
      );
    }
    if (topFlag) {
      list.push(
        `Watch out for "${FLAG_LABELS[topFlag.flag] || fmtLabel(topFlag.flag)}" (seen ${topFlag.count}x recently). Pause after each point and let the buyer respond.`
      );
    }
    list.push("Keep your opening under 15 seconds, confirm permission, and state one crisp value hook.");
    list.push("Before offering any discount, anchor ROI and ask what budget band works for them.");
    return list;
  }, [skills, topFlag]);

  async function refreshCurrent() {
    if (!id) return;
    const [prog] = await Promise.all([team<Progress>("/progress/" + id), loadOverview(id)]);
    setProgress(prog);
  }

  function copyBrief() {
    if (!current) return;
    const lines = [
      `# 1-on-1 Coaching Brief: ${current.trainee.name} (@${current.trainee.username})`,
      `- Calls reviewed: ${current.kpis?.total_calls ?? current.calls.length}`,
      `- Avg methodology: ${current.kpis?.avg_method ?? "—"} / 100 | Close rate: ${current.kpis?.close_rate_pct ?? 0}%`,
      `- Voice confidence avg: ${current.kpis?.avg_confidence ?? "—"} | Modulation avg: ${current.kpis?.avg_modulation ?? "—"}`,
      current.rewards ? `- Level ${current.rewards.level} (${current.rewards.earned} lifetime pts)` : "",
      skills[0] ? `- Top focus skill: ${skills[0][0]} (${skills[0][1]}/100)` : "",
      current.recurring_flags?.length
        ? `- Recurring flags: ${current.recurring_flags.map((f) => `${FLAG_LABELS[f.flag] || fmtLabel(f.flag)} (${f.count}x)`).join(", ")}`
        : "",
      current.assigned_drill
        ? `- Assigned drill: ${current.assigned_drill.skill} (${fmtLabel(current.assigned_drill.call_type)}, ${current.assigned_drill.difficulty}, target ${current.assigned_drill.target_score}+)`
        : "",
    ].filter(Boolean);
    void navigator.clipboard.writeText(lines.join("\n"));
    setNotice("1-on-1 coaching brief copied to clipboard.");
    setTimeout(() => setNotice(""), 3000);
  }

  function exportCsv() {
    if (!current) return;
    const header = ["date", "call_type", "language", "difficulty", "outcome", "sales_score", "confidence", "modulation", "flags"];
    const body = filteredCalls.map((c) =>
      [
        c.date,
        c.kind || "",
        c.language || "english",
        c.difficulty || "",
        c.outcome,
        c.method ?? "",
        c.confidence ?? "",
        c.modulation ?? "",
        (c.flags || []).join("; "),
      ]
        .map(csvCell)
        .join(",")
    );
    const blob = new Blob([[header.join(","), ...body].join("\n")], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `pitchcraft-${current.trainee.username || "trainee"}-scores.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  const activeCardObj = current?.rewards?.cards.find((c) => c.key === current.rewards?.active);

  return (
    <main className="mx-auto max-w-6xl space-y-5 px-4 py-8">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <a href="/" className="text-sm text-sky-200 hover:text-white">
          ← Back to PitchCraft
        </a>
        {notice && (
          <span role="status" className="rounded-full border border-emerald-400/35 bg-emerald-400/15 px-3 py-1 text-xs text-emerald-200">
            {notice}
          </span>
        )}
      </div>

      <header className={panel + " workspace-intro animate-fade-up"}>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h1 className="text-3xl font-bold text-white">Supervisor dashboard</h1>
            <p className="mt-1.5 text-sm text-slate-300">
              Compare trainees, spot recurring mistakes, assign targeted drills, and send coaching notes. Raw transcripts and recordings stay private.
            </p>
          </div>
          {current && (
            <div className="flex flex-wrap gap-2">
              <button type="button" className={ghostBtn} onClick={copyBrief}>
                Copy 1-on-1 Brief
              </button>
              <button type="button" className={ghostBtn} onClick={exportCsv}>
                Export CSV
              </button>
            </div>
          )}
        </div>

        {people && !people.length && (
          <p className="mt-4 text-sm text-slate-300">
            No trainees assigned yet. An admin can link accounts under <strong>Admin → Senior coaching</strong>.
          </p>
        )}

        {!!rosterSummary.length && (
          <>
            <div className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="surface-recessed rounded-xl p-3">
                <div className="text-xs text-slate-400">Assigned Trainees</div>
                <strong className="mt-1 block font-mono text-xl text-white">{teamStats.count}</strong>
              </div>
              <div className="surface-recessed rounded-xl p-3">
                <div className="text-xs text-slate-400">Team Avg Score</div>
                <strong className="mt-1 block font-mono text-xl text-teal-200">{teamStats.avg}</strong>
              </div>
              <div className="surface-recessed rounded-xl p-3">
                <div className="text-xs text-slate-400">Team Close Rate</div>
                <strong className="mt-1 block font-mono text-xl text-sky-200">{teamStats.closeAvg}</strong>
              </div>
              <div className="surface-recessed rounded-xl p-3">
                <div className="text-xs text-slate-400">Pending Notes</div>
                <strong className="mt-1 block font-mono text-xl text-amber-200">{teamStats.pending}</strong>
              </div>
            </div>

            <div className="mt-4 space-y-2">
              <input
                type="search"
                className={field + " sm:max-w-xs"}
                placeholder="Search trainees…"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
              <div className="overflow-x-auto rounded-2xl border border-white/10">
                <table className="w-full min-w-[680px] text-left text-xs">
                  <thead className="bg-white/5 text-slate-300">
                    <tr>
                      <th className="px-3 py-2.5">Trainee</th>
                      <th className="px-3 py-2.5">Level</th>
                      <th className="px-3 py-2.5">Calls</th>
                      <th className="px-3 py-2.5">Latest / Avg</th>
                      <th className="px-3 py-2.5">Close Rate</th>
                      <th className="px-3 py-2.5">Focus Skill</th>
                      <th className="px-3 py-2.5">Drill</th>
                      <th className="px-3 py-2.5">Pending</th>
                    </tr>
                  </thead>
                  <tbody>
                    {visibleRoster.map((row) => {
                      const active = row.id === id;
                      return (
                        <tr
                          key={row.id}
                          onClick={() => {
                            if (row.id !== id) {
                              setDraft("");
                              setProgress(undefined);
                              setError("");
                              setId(row.id);
                            }
                          }}
                          className={
                            "cursor-pointer border-t border-white/10 transition " +
                            (active ? "bg-sky-400/15" : "hover:bg-white/5")
                          }
                        >
                          <td className="px-3 py-2.5 font-medium text-white">
                            {row.name}
                            <div className="text-[11px] text-slate-400">@{row.username}</div>
                          </td>
                          <td className="px-3 py-2.5 text-slate-200">
                            L{row.level}
                            {row.active_card && <div className="text-[11px] text-teal-200">{row.active_card}</div>}
                          </td>
                          <td className="px-3 py-2.5 font-mono text-slate-200">{row.calls_count}</td>
                          <td className="px-3 py-2.5 font-mono">
                            <span className="text-white">{row.latest_method ?? "—"}</span>
                            <span className="text-slate-400"> / {row.avg_method ?? "—"}</span>
                            {row.trend_delta !== null && (
                              <span
                                className={
                                  "ml-1.5 text-[11px] " + (row.trend_delta < 0 ? "text-amber-300" : "text-emerald-300")
                                }
                              >
                                {row.trend_delta > 0 ? "+" : ""}
                                {row.trend_delta}
                              </span>
                            )}
                          </td>
                          <td className="px-3 py-2.5 font-mono text-slate-200">{row.close_rate_pct}%</td>
                          <td className="px-3 py-2.5 text-slate-300">
                            {row.weakest_skill ? `${row.weakest_skill.name} (${row.weakest_skill.score})` : "—"}
                          </td>
                          <td className="px-3 py-2.5">
                            {row.assigned_drill ? (
                              <span
                                className={
                                  "rounded-full border px-2 py-0.5 " +
                                  (row.assigned_drill.completed
                                    ? "border-emerald-400/30 bg-emerald-400/10 text-emerald-200"
                                    : "border-sky-400/30 bg-sky-400/10 text-sky-200")
                                }
                              >
                                {row.assigned_drill.skill}
                                {row.assigned_drill.completed ? " ✓" : ""}
                              </span>
                            ) : (
                              <span className="text-slate-500">None</span>
                            )}
                          </td>
                          <td className="px-3 py-2.5 font-mono text-amber-200">{row.pending_notes}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          </>
        )}
      </header>

      {error && (
        <p role="alert" className="text-sm text-amber-200">
          {error}
        </p>
      )}

      {current && (
        <>
          <section className={panel + " space-y-4"}>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-lg font-semibold text-white">
                  {current.trainee.name} · {filteredCalls.length} of {current.calls.length} calls
                </h2>
                {current.rewards && (
                  <p className="mt-0.5 text-xs text-slate-300">
                    Level {current.rewards.level} · {current.rewards.earned} lifetime pts · {current.rewards.balance} spendable
                    {activeCardObj &&
                      ` · ${activeCardObj.title} (${current.rewards.wins[activeCardObj.key] ?? 0}/${current.rewards.needed} wins)`}
                  </p>
                )}
              </div>
              <div className="grid grid-cols-3 gap-2">
                <select
                  className={field + " py-2 text-xs"}
                  aria-label="Call type"
                  value={filterKind}
                  onChange={(e) => setFilterKind(e.target.value)}
                >
                  <option value="">All types</option>
                  <option value="cold_call">Cold calls</option>
                  <option value="warm_inbound">Warm leads</option>
                </select>
                <select
                  className={field + " py-2 text-xs"}
                  aria-label="Outcome"
                  value={filterOutcome}
                  onChange={(e) => setFilterOutcome(e.target.value)}
                >
                  <option value="">All outcomes</option>
                  <option value="purchased">Purchased</option>
                  <option value="deferred_followup">Deferred follow-up</option>
                  <option value="walked_away">Walked away</option>
                  <option value="hung_up">Hung up</option>
                </select>
                <select
                  className={field + " py-2 text-xs"}
                  aria-label="Language"
                  value={filterLang}
                  onChange={(e) => setFilterLang(e.target.value)}
                >
                  <option value="">All languages</option>
                  {languages.map((l) => (
                    <option key={l} value={l}>
                      {l}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            {current.kpis && (
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
                <div className="surface-recessed rounded-xl p-3">
                  <div className="text-[11px] text-slate-400">Avg / Best Sales</div>
                  <strong className="font-mono text-lg text-white">
                    {current.kpis.avg_method ?? "—"} / {current.kpis.best_method ?? "—"}
                  </strong>
                </div>
                <div className="surface-recessed rounded-xl p-3">
                  <div className="text-[11px] text-slate-400">Close Rate</div>
                  <strong className="font-mono text-lg text-emerald-200">{current.kpis.close_rate_pct}%</strong>
                </div>
                <div className="surface-recessed rounded-xl p-3">
                  <div className="text-[11px] text-slate-400">Follow-up Rate</div>
                  <strong className="font-mono text-lg text-sky-200">{current.kpis.followup_rate_pct}%</strong>
                </div>
                <div className="surface-recessed rounded-xl p-3">
                  <div className="text-[11px] text-slate-400">Avg Confidence</div>
                  <strong className="font-mono text-lg text-teal-200">{current.kpis.avg_confidence ?? "—"}</strong>
                </div>
                <div className="surface-recessed rounded-xl p-3">
                  <div className="text-[11px] text-slate-400">Avg Modulation</div>
                  <strong className="font-mono text-lg text-cyan-200">{current.kpis.avg_modulation ?? "—"}</strong>
                </div>
              </div>
            )}

            <div className="grid gap-3 sm:grid-cols-3">
              <Trend name="Sales technique" scores={filteredCalls.map((c) => c.method)} />
              <Trend name="Vocal confidence" scores={filteredCalls.map((c) => c.confidence)} />
              <Trend name="Modulation" scores={filteredCalls.map((c) => c.modulation)} />
            </div>

            {!!current.recurring_flags?.length && (
              <div className="surface-recessed rounded-2xl p-3.5">
                <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-amber-200">
                  Recurring coaching flags (last 20 calls)
                </div>
                <div className="flex flex-wrap gap-2">
                  {current.recurring_flags.map((f) => (
                    <span
                      key={f.flag}
                      className="rounded-full border border-amber-400/30 bg-amber-400/10 px-3 py-1 text-xs text-amber-100"
                    >
                      {FLAG_LABELS[f.flag] || fmtLabel(f.flag)} · <strong>{f.count}x</strong>
                    </span>
                  ))}
                </div>
              </div>
            )}

            {!!skills.length && (
              <div>
                <h3 className="mb-1 font-semibold text-white">For your next one-on-one</h3>
                <p className="mb-3 text-sm text-teal-200">
                  Role-play <strong>{skills[0][0].toLowerCase()}</strong> together ({skills[0][1]}/100 on latest call). Ask{" "}
                  {current.trainee.name} to try a second approach, then compare the next call.
                </p>
                <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                  {skills.map(([name]) => (
                    <Trend key={name} name={name} scores={filteredCalls.map((c) => c.skills[name] ?? null)} />
                  ))}
                </div>
              </div>
            )}

            <details className="mt-2" open={filteredCalls.length <= 5}>
              <summary className="cursor-pointer py-2 text-sm font-semibold text-sky-200">
                Call history ({filteredCalls.length})
              </summary>
              <div className="divide-y divide-white/10">
                {filteredCalls.map((c, i) => (
                  <div key={i} className="space-y-1.5 py-3 text-sm">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="flex flex-wrap items-center gap-2 text-slate-200">
                        <strong className="font-mono text-xs text-slate-300">{c.date}</strong>
                        <span>{fmtLabel(c.kind)}</span>
                        {c.language && (
                          <span className="rounded-full border border-white/15 bg-white/5 px-2 py-0.5 text-[11px] text-slate-300">
                            {c.language}
                          </span>
                        )}
                        {c.difficulty && (
                          <span className="rounded-full border border-white/15 bg-white/5 px-2 py-0.5 text-[11px] text-slate-300">
                            {c.difficulty}
                          </span>
                        )}
                      </span>
                      <span className={"rounded-full border px-2.5 py-0.5 text-xs " + outcomeTone(c.outcome)}>
                        {fmtLabel(c.outcome)}
                      </span>
                    </div>
                    <div className="flex flex-wrap items-center gap-3 text-xs text-slate-300">
                      <span>Sales {c.method ?? "—"}</span>
                      <span>Confidence {c.confidence ?? "—"}</span>
                      <span>Modulation {c.modulation ?? "—"}</span>
                      {c.combined_score != null && <span className="text-teal-200">Combined {c.combined_score}</span>}
                    </div>
                    {!!c.flags?.length && (
                      <div className="flex flex-wrap gap-1.5">
                        {c.flags.map((fl) => (
                          <span
                            key={fl}
                            className="rounded-full border border-amber-400/20 bg-amber-400/5 px-2 py-0.5 text-[11px] text-amber-200"
                          >
                            {FLAG_LABELS[fl] || fmtLabel(fl)}
                          </span>
                        ))}
                      </div>
                    )}
                    <Fluency report={c} />
                    {c.sections?.map(
                      (s, si) =>
                        s.tip && (
                          <p key={si} className="text-xs text-slate-300">
                            Mic sample {s.start_s}–{s.end_s}s · Confidence {s.confidence} · Modulation {s.modulation}
                            {s.tone && (
                              <span className="text-teal-200">
                                {" "}
                                · {s.tone} · {s.tone_cue}
                              </span>
                            )}{" "}
                            — {s.tip}
                          </p>
                        )
                    )}
                  </div>
                ))}
              </div>
            </details>
          </section>

          <div className="grid gap-5 lg:grid-cols-2">
            {/* Assign Next Practice Drill */}
            <section className={panel + " space-y-3"}>
              <div className="flex items-center justify-between gap-2">
                <h2 className="font-semibold text-white">Assign next practice drill</h2>
                {current.assigned_drill && (
                  <button
                    type="button"
                    disabled={busy}
                    className="text-xs text-rose-200 hover:underline disabled:opacity-50"
                    onClick={async () => {
                      setBusy(true);
                      setError("");
                      try {
                        await team("/drill/" + id, "PUT", { drill: null });
                        await refreshCurrent();
                        setNotice("Drill cleared.");
                      } catch {
                        setError("Could not clear drill.");
                      } finally {
                        setBusy(false);
                      }
                    }}
                  >
                    Clear drill
                  </button>
                )}
              </div>
              <form
                className="space-y-3"
                onSubmit={async (e) => {
                  e.preventDefault();
                  setBusy(true);
                  setError("");
                  try {
                    await team("/drill/" + id, "PUT", {
                      drill: {
                        skill: drillSkill.trim(),
                        call_type: drillType,
                        difficulty: drillDiff,
                        target_score: drillTarget,
                        note: drillNote.trim(),
                      },
                    });
                    await refreshCurrent();
                    setNotice("Practice drill assigned to " + current.trainee.name + ".");
                  } catch {
                    setError("Could not save drill assignment.");
                  } finally {
                    setBusy(false);
                  }
                }}
              >
                <div className="grid gap-3 sm:grid-cols-2">
                  <label className="text-xs text-slate-300">
                    Focus skill
                    <input
                      className={field + " mt-1"}
                      required
                      maxLength={60}
                      value={drillSkill}
                      onChange={(e) => setDrillSkill(e.target.value)}
                    />
                  </label>
                  <label className="text-xs text-slate-300">
                    Target score
                    <input
                      type="number"
                      min={40}
                      max={100}
                      className={field + " mt-1"}
                      value={drillTarget}
                      onChange={(e) => setDrillTarget(Number(e.target.value))}
                    />
                  </label>
                  <label className="text-xs text-slate-300">
                    Call type
                    <select
                      className={field + " mt-1"}
                      value={drillType}
                      onChange={(e) => setDrillType(e.target.value as "cold_call" | "warm_inbound")}
                    >
                      <option value="cold_call">Cold call</option>
                      <option value="warm_inbound">Warm lead</option>
                    </select>
                  </label>
                  <label className="text-xs text-slate-300">
                    Difficulty
                    <select
                      className={field + " mt-1"}
                      value={drillDiff}
                      onChange={(e) => setDrillDiff(e.target.value as "easy" | "medium" | "hard")}
                    >
                      <option value="easy">Easy</option>
                      <option value="medium">Medium</option>
                      <option value="hard">Hard</option>
                    </select>
                  </label>
                </div>
                <label className="block text-xs text-slate-300">
                  Short instruction (optional)
                  <input
                    className={field + " mt-1"}
                    maxLength={300}
                    placeholder="e.g. Confirm budget range before proposing the annual plan"
                    value={drillNote}
                    onChange={(e) => setDrillNote(e.target.value)}
                  />
                </label>
                <button disabled={busy || !drillSkill.trim()} className={button}>
                  Assign drill to dashboard
                </button>
              </form>
            </section>

            {/* Suggestions with Quick Templates, Filter & Delete */}
            <section className={panel + " space-y-3"}>
              <h2 className="font-semibold text-white">Coaching notes for {current.trainee.name}</h2>
              <div className="flex flex-wrap gap-1.5">
                {quickTemplates.map((tpl, idx) => (
                  <button
                    key={idx}
                    type="button"
                    className="rounded-full border border-sky-300/25 bg-sky-400/10 px-2.5 py-1 text-[11px] text-sky-100 hover:bg-sky-400/20"
                    onClick={() => setDraft((prev) => (prev ? prev + "\n" + tpl : tpl))}
                  >
                    + Quick tip {idx + 1}
                  </button>
                ))}
              </div>
              <form
                onSubmit={async (e) => {
                  e.preventDefault();
                  setBusy(true);
                  setError("");
                  try {
                    await team("/suggest/" + id, "POST", { message: draft.trim() });
                    setDraft("");
                    await refreshCurrent();
                    setNotice("Coaching note sent.");
                  } catch {
                    setError("Could not confirm the update. Reload before retrying.");
                  } finally {
                    setBusy(false);
                  }
                }}
              >
                <textarea
                  aria-label="Private suggestion"
                  className={field}
                  rows={3}
                  disabled={busy}
                  maxLength={800}
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  placeholder="Suggest one specific change for the next call…"
                />
                <button disabled={busy || !draft.trim()} className={button + " mt-2"}>
                  Send to trainee dashboard
                </button>
              </form>
              <div className="flex items-center gap-2 pt-1 text-xs">
                {(["all", "pending", "ack"] as const).map((k) => (
                  <button
                    key={k}
                    type="button"
                    onClick={() => setNoteFilter(k)}
                    className={
                      "rounded-full border px-2.5 py-1 " +
                      (noteFilter === k
                        ? "border-teal-300/50 bg-teal-400/20 text-teal-100"
                        : "border-white/10 bg-white/5 text-slate-300 hover:bg-white/10")
                    }
                  >
                    {k === "all" ? `All (${current.notes.length})` : k === "pending" ? "Pending" : "Acknowledged"}
                  </button>
                ))}
              </div>
              <div className="max-h-72 overflow-y-auto">
                <Notes
                  notes={filteredNotes}
                  busy={busy}
                  onDelete={async (nid) => {
                    setBusy(true);
                    setError("");
                    try {
                      await team("/notes/" + nid, "DELETE");
                      await refreshCurrent();
                      setNotice("Note deleted.");
                    } catch {
                      setError("Could not delete note.");
                    } finally {
                      setBusy(false);
                    }
                  }}
                />
              </div>
            </section>
          </div>
        </>
      )}
    </main>
  );
}
