"use client";

import { useEffect, useState, type CSSProperties } from "react";
import { API_BASE, apiFetch, extractApiError } from "@/lib/api";
import styles from "./Rewards.module.css";

type Difficulty = "easy" | "medium" | "hard";
type Card = {
  key: string; title: string; price: number; stage: string; goal: string; target: number;
  buyer: string; difficulty: Difficulty; bonus: number;
};
type Quest = {
  key: string; title: string; target: number; progress: number; reward: number;
  completed: boolean; claimed: boolean; claimable: boolean;
};
type ShopItem = {
  key: string; title: string; price: number; max_owned: number; description: string;
};
type RankInfo = {
  name: string; tier: string; base_at: number; next_name: string | null; next_at: number | null; progress_pct: number;
};
type LeaderRow = {
  name: string; rank: string; active_card: string; streak_days: number;
  weekly_points: number; earned: number; is_you: boolean;
};
type LeaderboardData = { week: string; weekly: LeaderRow[]; all_time: LeaderRow[] };

const skillNames: Record<string, string> = {
  discovery_spin: "Discovery",
  value_anchoring: "Value",
  margin_batna: "Margin",
  objection_resolution: "Objections",
  closing_commitment: "Closing",
};

type Wallet = {
  level: number; level_size: number; balance: number; earned: number; best?: number;
  rank?: RankInfo;
  streak_days?: number; best_streak?: number; streak_multiplier?: number;
  streak_freezes?: number; double_boosts?: number; boost_armed?: boolean;
  weekly_points?: number;
  quests?: Quest[];
  shop?: ShopItem[];
  wins: Record<string, number>; needed: number; recent: { label: string; amount: number }[];
  shared_demo: boolean; calls: number; owned: string[]; active: string; cards: Card[];
};

export type Receipt = {
  points: number; short_call?: boolean; level?: number; level_up?: boolean; reason?: string;
  rank?: RankInfo; rank_up?: boolean;
  streak_days?: number; streak_multiplier?: number; freeze_used?: boolean;
  boost_triggered?: boolean; boost_missed?: boolean; claimable_quests?: number;
  breakdown?: {
    performance: number; milestone: number; personal_best: number;
    streak_bonus?: number; boost_bonus?: number; challenge: number;
  };
  challenge?: { title: string; goal: string; target: number; stage_score?: number; advanced: boolean; wins: number; needed: number };
};

const colors: Record<string, string> = {
  ocean: "#7dd3fc",
  mint: "#5eead4",
  sunset: "#fdb778",
  cosmos: "#ceadff",
  apex: "#f472b6",
  titan: "#fde047",
};

function skin(key: string) {
  return { "--tint": colors[key] ?? colors.ocean } as CSSProperties;
}

function Crest({ kind }: { kind: string }) {
  const marks: Record<string, string> = {
    ocean: "M12 3l2.8 6.1 6.7.9-4.9 4.6 1.3 6.6L12 18l-5.9 3.2 1.3-6.6L2.5 10l6.7-.9Z",
    mint: "M12 2l9 10-9 10-9-10Z M8 13l3 3 5-7",
    sunset: "M3 18h18M5 21h14M6 15a6 6 0 1 1 12 0M12 2v3M2 7l2 2M22 7l-2 2",
    cosmos: "M8 6a7 7 0 1 1 8 12A7 7 0 0 1 8 6ZM5 12C-6 25 24 12 22 6q-1-1-5 0",
    apex: "M4 18L12 4l8 14H4z M12 10v4",
    titan: "M3 7l4.5 5L12 5l4.5 7L21 7l-2 12H5L3 7z",
  };
  return (
    <span className={styles.crest} aria-hidden="true">
      <svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
        <path d={marks[kind] ?? marks.ocean} />
      </svg>
    </span>
  );
}

export function CallReward({ receipt }: { receipt: Receipt }) {
  const b = receipt.breakdown;
  const mission = receipt.challenge;
  const parts = b
    ? [
        `${b.performance} technique`,
        b.milestone ? `+${b.milestone} for 80+` : "",
        b.personal_best ? `+${b.personal_best} personal best` : "",
        b.streak_bonus ? `+${b.streak_bonus} streak` : "",
        b.boost_bonus ? `+${b.boost_bonus} 2× boost` : "",
        b.challenge ? `+${b.challenge} mastery` : "",
      ].filter(Boolean)
    : [];

  return (
    <section className={styles.panel} style={skin(receipt.rank_up ? "titan" : "mint")} aria-label="Practice points">
      <div className={styles.row}>
        <Crest kind={receipt.rank_up ? "titan" : "mint"} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <strong className="text-white">
              {receipt.reason ? "Practice points" : `+${receipt.points} points`}
            </strong>
            {receipt.rank_up && receipt.rank && (
              <span className={styles.tag}>Promoted to {receipt.rank.name}!</span>
            )}
            {!receipt.rank_up && receipt.level_up && (
              <span className={styles.tag}>Level {receipt.level} reached</span>
            )}
            {!!receipt.streak_days && receipt.streak_days > 0 && !receipt.short_call && (
              <span className={`${styles.pill} ${styles.streakPill}`}>
                🔥 {receipt.streak_days}-day streak
                {receipt.streak_multiplier && receipt.streak_multiplier > 1 ? ` · ${receipt.streak_multiplier}×` : ""}
              </span>
            )}
            {receipt.freeze_used && (
              <span className={styles.pill}>Streak Freeze used</span>
            )}
            {receipt.boost_triggered && (
              <span className={`${styles.pill} ${styles.boostPill}`}>2× Boost hit!</span>
            )}
            {receipt.boost_missed && (
              <span className={styles.pill}>2× Boost spent (needed 70+)</span>
            )}
          </div>
          <p className={styles.small}>{receipt.reason ?? parts.join(" · ")}</p>
          {receipt.short_call && (
            <p className={styles.small}>Short call · 10% points. Take two different turns for full points, streaks, and bonuses.</p>
          )}
          {mission && !receipt.short_call && (
            <p className="mt-1 text-xs font-medium text-teal-200">
              {mission.title} · {mission.wins}/{mission.needed} wins ·{" "}
              {mission.wins >= mission.needed
                ? "Mastered! Equip another card to start a new challenge."
                : mission.advanced
                ? `Challenge win! You scored ${mission.stage_score}/100.`
                : `${mission.goal} and score ${mission.target}+ for that skill.`}
            </p>
          )}
          {!!receipt.claimable_quests && receipt.claimable_quests > 0 && (
            <p className="mt-1 text-xs font-semibold text-amber-200">
              {receipt.claimable_quests} Daily Quest{receipt.claimable_quests > 1 ? "s" : ""} ready to claim in Rewards!
            </p>
          )}
        </div>
        <a href="/#rewards" className={styles.button}>
          {receipt.claimable_quests ? "Claim quest →" : "View rewards"}
        </a>
      </div>
    </section>
  );
}

export function Rewards({
  onPlay,
  disabled,
}: {
  onPlay: (opts: { archetypeOverride: string; difficultyOverride: Difficulty }) => void;
  disabled: boolean;
}) {
  const [wallet, setWallet] = useState<Wallet>();
  const [leader, setLeader] = useState<LeaderboardData>();
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<"cards" | "shop" | "board" | "history">("cards");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let current = true;
    const load = async () => {
      try {
        const res = await apiFetch(`${API_BASE}/api/rewards`, { cache: "no-store" });
        if (!res.ok) throw Error();
        const result: Wallet = await res.json();
        if (!current) return;
        setWallet(result);
        if (location.hash === "#rewards") {
          setOpen(true);
          requestAnimationFrame(() => document.getElementById("rewards")?.scrollIntoView());
        }
      } catch {
        if (current) setError("Rewards unavailable. You can still practice.");
      }
    };
    void load();
    return () => {
      current = false;
    };
  }, [attempt]);

  useEffect(() => {
    if (!open || tab !== "board") return;
    let active = true;
    apiFetch(`${API_BASE}/api/rewards/leaderboard`, { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((d: LeaderboardData | null) => {
        if (active && d) setLeader(d);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [open, tab, wallet?.earned]);

  async function postAction(path: string, successMsg: (next: Wallet) => string, fallbackErr: string) {
    if (pending) return;
    setPending(true);
    setError("");
    setNotice("");
    try {
      const res = await apiFetch(`${API_BASE}/api/rewards${path}`, { method: "POST" });
      if (!res.ok) throw Error(await extractApiError(res, fallbackErr));
      const next: Wallet = await res.json();
      setWallet(next);
      setNotice(successMsg(next));
    } catch (e) {
      setError(e instanceof Error ? e.message : fallbackErr);
    } finally {
      setPending(false);
    }
  }

  if (!wallet) {
    return error ? (
      <p className="mb-5 text-sm text-slate-300">
        {error}{" "}
        <button
          className="underline"
          onClick={() => {
            setError("");
            setAttempt((a) => a + 1);
          }}
        >
          Retry
        </button>
      </p>
    ) : null;
  }

  const current = wallet.cards.find((c) => c.key === wallet.active);
  const wins = wallet.wins[wallet.active] ?? 0;
  const mastered = wins >= wallet.needed;
  const rank = wallet.rank;
  const progressPct = rank ? rank.progress_pct : (100 * (wallet.earned % wallet.level_size)) / wallet.level_size;
  const quests = wallet.quests ?? [];
  const claimableCount = quests.filter((q) => q.claimable).length;
  const streak = wallet.streak_days ?? 0;
  const mult = wallet.streak_multiplier ?? 1;
  const freezes = wallet.streak_freezes ?? 0;
  const boosts = wallet.double_boosts ?? 0;
  const armed = Boolean(wallet.boost_armed);

  return (
    <section id="rewards" aria-label="Practice rewards" className={styles.panel} style={skin(wallet.active)}>
      <div className={styles.row}>
        <Crest kind={wallet.active} />
        <div className="flex-1 sm:flex-none">
          <p className={styles.eyebrow}>
            {wallet.shared_demo ? "Shared demo · " : ""}
            {rank ? rank.name : `Level ${wallet.level}`}
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <strong className="text-white">{current?.title}</strong>
            <span className={`${styles.pill} ${streak >= 2 ? styles.streakPill : ""}`}>
              🔥 {streak}d{mult > 1 ? ` · ${mult}×` : ""}
            </span>
            {freezes > 0 && <span className={styles.pill} title="Auto-protects your streak if you miss 1 day">🛡 {freezes}</span>}
            {armed && <span className={`${styles.pill} ${styles.boostPill}`}>2× Armed</span>}
          </div>
        </div>
        <div className={styles.track}>
          <div className="mb-1.5 flex justify-between gap-3 text-xs text-slate-300">
            <span>{wallet.earned} lifetime XP · {wallet.weekly_points ?? 0} this week</span>
            <span>
              {rank?.next_at != null
                ? `${rank.next_at - wallet.earned} to ${rank.next_name}`
                : "Max Rank"}
            </span>
          </div>
          <div
            role="progressbar"
            aria-label="Rank progress"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={progressPct}
            className={styles.rail}
          >
            <div style={{ width: `${progressPct}%` }} />
          </div>
        </div>
        <button
          type="button"
          className={styles.button}
          aria-controls="rewards-hub"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
        >
          {wallet.balance} pts · {claimableCount > 0 ? `${claimableCount} Ready` : open ? "Close" : "Hub"} {open ? "−" : "+"}
        </button>
      </div>

      {/* Always-visible Daily Quests Strip */}
      {quests.length > 0 && (
        <div className={styles.questGrid}>
          {quests.map((q) => (
            <div key={q.key} className={`${styles.questCard} ${q.claimable ? styles.questReady : ""}`}>
              <div>
                <div className="flex items-center justify-between gap-2 text-[11px]">
                  <span className="font-semibold uppercase tracking-wide text-slate-400">Daily Quest</span>
                  <span className="font-mono font-bold text-teal-200">+{q.reward} pts</span>
                </div>
                <p className="mt-1 text-xs font-medium text-white">{q.title}</p>
              </div>
              <div className="flex items-center justify-between gap-2 pt-1">
                <span className="font-mono text-[11px] text-slate-300">
                  {q.progress}/{q.target}
                </span>
                {q.claimed ? (
                  <span className="text-[11px] font-semibold text-emerald-300">✓ Claimed</span>
                ) : q.claimable ? (
                  <button
                    type="button"
                    disabled={pending}
                    className={styles.claimBtn}
                    onClick={() =>
                      void postAction(
                        `/quests/${q.key}/claim`,
                        () => `Claimed +${q.reward} pts!`,
                        "Could not claim quest."
                      )
                    }
                  >
                    Claim +{q.reward}
                  </button>
                ) : (
                  <span className="text-[11px] text-slate-400">In progress</span>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Active Challenge & Quick Launch */}
      {current && (
        <div className={styles.mission}>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className={styles.eyebrow}>{mastered ? "Mastered" : "Active challenge"}</span>
              <span className={styles.pips} aria-hidden="true">
                {Array.from({ length: wallet.needed }, (_, i) => (
                  <i key={i} data-won={i < wins} />
                ))}
              </span>
              <span className="text-xs font-medium text-slate-200">
                {wins}/{wallet.needed} wins {!mastered && `· +${current.bonus} pts at mastery`}
              </span>
            </div>
            <p className={styles.small}>
              {mastered
                ? "Equip another card to start the next challenge."
                : `${current.goal} and score ${current.target}+ in ${skillNames[current.stage] ?? current.stage}.`}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {boosts > 0 && !mastered && (
              <button
                type="button"
                disabled={pending}
                aria-pressed={armed}
                className={styles.boostBtn}
                onClick={() =>
                  void postAction(
                    "/boost/arm",
                    (next) => (next.boost_armed ? "2× High-Stakes Boost armed for next call (70+ to double)!" : "2× Boost disarmed."),
                    "Could not toggle boost."
                  )
                }
              >
                {armed ? "2× Armed ✓" : `Arm 2× (${boosts})`}
              </button>
            )}
            {mastered ? (
              <button
                type="button"
                className={styles.play}
                onClick={() => {
                  setOpen(true);
                  setTab("cards");
                }}
              >
                Choose card →
              </button>
            ) : (
              <button
                type="button"
                className={styles.play}
                disabled={disabled || pending}
                onClick={() =>
                  onPlay({ archetypeOverride: current.buyer, difficultyOverride: current.difficulty })
                }
              >
                Play · {current.difficulty} →
              </button>
            )}
          </div>
        </div>
      )}

      {/* Expandable Tabbed Gaming Hub */}
      <div hidden={!open} id="rewards-hub" className="mt-5 border-t border-white/10 pt-4">
        <div role="tablist" className={styles.tabs}>
          {(
            [
              ["cards", `Cards (${wallet.cards.length})`],
              ["shop", `Power-Ups (${freezes + boosts})`],
              ["board", "Leaderboard"],
              ["history", "History"],
            ] as const
          ).map(([k, label]) => (
            <button
              key={k}
              type="button"
              role="tab"
              aria-selected={tab === k}
              className={styles.tab}
              onClick={() => setTab(k)}
            >
              {label}
            </button>
          ))}
        </div>

        {tab === "cards" && (
          <>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="font-semibold text-white">Your player cards</h2>
              <span className={styles.small}>
                {wallet.calls} scored calls · Best {wallet.best == null ? "—" : wallet.best + "/100"} · Best streak {wallet.best_streak ?? 0}d
              </span>
            </div>
            <p className={styles.small}>
              Unlock elite cards to access higher mastery bonuses. Switch freely without losing wins, rank, or streak.
            </p>
            <div className="my-4 grid grid-cols-2 gap-3 md:grid-cols-3">
              {wallet.cards.map((card) => {
                const owned = wallet.owned.includes(card.key);
                const active = card.key === wallet.active;
                const short = !owned && wallet.balance < card.price;
                return (
                  <button
                    type="button"
                    className={styles.card}
                    style={skin(card.key)}
                    key={card.key}
                    disabled={pending || active || short}
                    aria-pressed={active}
                    onClick={() =>
                      void postAction(
                        `/cards/${card.key}`,
                        (next) => `${card.title} equipped. ${next.balance} points left.`,
                        "Could not equip card."
                      )
                    }
                  >
                    <Crest kind={card.key} />
                    <strong className="text-sm">{card.title}</strong>
                    <span className="text-xs text-slate-200">
                      {skillNames[card.stage] ?? card.stage} {card.target}+ · {wallet.wins[card.key] ?? 0}/{wallet.needed}
                    </span>
                    <span className="text-xs">
                      {active
                        ? "✓ Equipped"
                        : owned
                        ? "Equip free"
                        : short
                        ? `${card.price} pts · ${card.price - wallet.balance} to go`
                        : `Unlock for ${card.price} pts`}
                    </span>
                  </button>
                );
              })}
            </div>
          </>
        )}

        {tab === "shop" && (
          <div className="grid gap-3 sm:grid-cols-2">
            {(wallet.shop ?? []).map((item) => {
              const owned = item.key === "streak_freeze" ? freezes : boosts;
              const maxed = owned >= item.max_owned;
              const short = wallet.balance < item.price;
              return (
                <div key={item.key} className={styles.questCard}>
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <strong className="text-sm text-white">{item.title}</strong>
                      <span className="font-mono text-xs text-teal-200">
                        {owned}/{item.max_owned}
                      </span>
                    </div>
                    <p className={styles.small}>{item.description}</p>
                  </div>
                  <button
                    type="button"
                    disabled={pending || maxed || short}
                    className={styles.button + " mt-2"}
                    onClick={() =>
                      void postAction(
                        `/shop/${item.key}`,
                        (next) => `Bought ${item.title}. ${next.balance} points left.`,
                        "Could not buy power-up."
                      )
                    }
                  >
                    {maxed ? "Max owned" : short ? `${item.price} pts · Need ${item.price - wallet.balance} more` : `Buy for ${item.price} pts`}
                  </button>
                </div>
              );
            })}
          </div>
        )}

        {tab === "board" && (
          <div className="space-y-3">
            <div className="flex items-center justify-between text-xs text-slate-300">
              <span>Weekly standings ({leader?.week ?? "current week"}) · Privacy-safe (points &amp; streak only)</span>
            </div>
            {!leader ? (
              <p className={styles.small}>Loading leaderboard…</p>
            ) : (
              <div className="overflow-x-auto rounded-2xl border border-white/10">
                <table className="w-full text-left text-xs">
                  <thead className="bg-white/5 text-slate-300">
                    <tr>
                      <th className="px-3 py-2">#</th>
                      <th className="px-3 py-2">Rep</th>
                      <th className="px-3 py-2">Rank</th>
                      <th className="px-3 py-2">Streak</th>
                      <th className="px-3 py-2 text-right">Weekly</th>
                      <th className="px-3 py-2 text-right">Lifetime</th>
                    </tr>
                  </thead>
                  <tbody>
                    {leader.weekly.map((r, i) => (
                      <tr key={i} className={"border-t border-white/10 " + (r.is_you ? "bg-teal-400/15" : "")}>
                        <td className="px-3 py-2 font-mono text-slate-300">{i + 1}</td>
                        <td className="px-3 py-2 font-semibold text-white">
                          {r.name} {r.is_you && <span className="text-teal-200">(You)</span>}
                        </td>
                        <td className="px-3 py-2 text-slate-200">{r.rank}</td>
                        <td className="px-3 py-2 font-mono text-amber-200">🔥 {r.streak_days}d</td>
                        <td className="px-3 py-2 text-right font-mono text-teal-200">{r.weekly_points}</td>
                        <td className="px-3 py-2 text-right font-mono text-slate-300">{r.earned}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}

        {tab === "history" && (
          wallet.recent.length > 0 ? (
            <ul className="text-xs text-slate-300">
              {wallet.recent.map((event, i) => (
                <li key={i} className="flex justify-between border-t border-white/10 py-2">
                  <span>{event.label}</span>
                  <span className={event.amount < 0 ? "text-amber-200" : "text-emerald-200"}>
                    {event.amount > 0 && "+"}
                    {event.amount} pts
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className={styles.small}>Complete a qualifying call to start your points history.</p>
          )
        )}

        <p role="status" className="mt-3 text-sm text-emerald-200">
          {notice}
        </p>
        {error && (
          <p role="alert" className="mt-2 text-sm text-rose-200">
            {error}
          </p>
        )}
      </div>
    </section>
  );
}
