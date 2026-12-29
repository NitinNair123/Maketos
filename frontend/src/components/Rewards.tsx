"use client";

import { useEffect, useState, type CSSProperties } from "react";
import { API_BASE, apiFetch, extractApiError } from "@/lib/api";
import styles from "./Rewards.module.css";

type Difficulty = "easy" | "medium" | "hard";
type Card = {
  key: string; title: string; price: number; stage: string; goal: string; target: number;
  buyer: string; difficulty: Difficulty; bonus: number;
};
const skillNames: Record<string, string> = {
  discovery_spin: "Discovery", value_anchoring: "Value", margin_batna: "Margin", objection_resolution: "Objections",
};
type Wallet = {
  level: number; level_size: number; balance: number; earned: number; best?: number;
  wins: Record<string, number>; needed: number; recent: { label: string; amount: number }[];
  shared_demo: boolean; calls: number; owned: string[]; active: string; cards: Card[];
};
export type Receipt = {
  points: number; short_call?: boolean; level?: number; level_up?: boolean; reason?: string;
  breakdown?: { performance: number; milestone: number; personal_best: number; challenge: number };
  challenge?: { title: string; goal: string; target: number; stage_score?: number; advanced: boolean; wins: number; needed: number };
};

const colors: Record<string, string> = {
  ocean: "#7dd3fc", mint: "#5eead4", sunset: "#fdb778", cosmos: "#ceadff",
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
  };
  return <span className={styles.crest} aria-hidden="true">
    <svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
      <path d={marks[kind] ?? marks.ocean} />
    </svg>
  </span>;
}

export function CallReward({ receipt }: { receipt: Receipt }) {
  const b = receipt.breakdown;
  const mission = receipt.challenge;
  return <section className={styles.panel} style={skin("mint")} aria-label="Practice points">
    <div className={styles.row}>
      <Crest kind="mint" />
      <div className="min-w-0 flex-1">
        <strong className="text-white">{receipt.reason ? "Practice points" : `+${receipt.points} points`}
          {receipt.level_up && <span className={styles.tag}>Level {receipt.level} reached</span>}
        </strong>
        <p className={styles.small}>{receipt.reason ?? (b && [
          `${b.performance} for technique`, b.milestone && "+15 for scoring 80+",
          b.personal_best && "+10 for a personal best", b.challenge && `+${b.challenge} for mastery`,
        ].filter(Boolean).join(" · "))}</p>
        {receipt.short_call && <p className={styles.small}>Short call · 10% points. Take two different turns for full points and bonuses.</p>}
        {mission && !receipt.short_call && <p className="mt-1 text-xs font-medium text-teal-200">
          {mission.title} · {mission.wins}/{mission.needed} wins · {mission.wins >= mission.needed
            ? "Mastered! Equip another card to start a challenge."
            : mission.advanced ? `Challenge win! You scored ${mission.stage_score}/100.`
            : `${mission.goal} and score ${mission.target}+ for that skill.`}
        </p>}
      </div>
      <a href="/#rewards" className={styles.button}>View rewards</a>
    </div>
  </section>;
}

export function Rewards({ onPlay, disabled }: {
  onPlay: (opts: { archetypeOverride: string; difficultyOverride: Difficulty }) => void;
  disabled: boolean;
}) {
  const [wallet, setWallet] = useState<Wallet>();
  const [open, setOpen] = useState(false);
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
    return () => { current = false; };
  }, [attempt]);

  async function equip(card: Card) {
    if (pending) return;
    setPending(true);
    setError("");
    setNotice("");
    try {
      const res = await apiFetch(`${API_BASE}/api/rewards/cards/${card.key}`, { method: "POST" });
      if (!res.ok) throw Error(await extractApiError(res, "Could not equip card."));
      const next: Wallet = await res.json();
      setWallet(next);
      setNotice(`${card.title} equipped. ${next.balance} points left.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not equip card.");
    } finally {
      setPending(false);
    }
  }
  if (!wallet) return error ? <p className="mb-5 text-sm text-slate-300">{error} <button className="underline" onClick={() => { setError(""); setAttempt(a => a + 1); }}>Retry</button></p> : null;
  const current = wallet.cards.find(c => c.key === wallet.active);
  const wins = wallet.wins[wallet.active] ?? 0;
  const mastered = wins >= wallet.needed;
  const progress = wallet.earned % wallet.level_size;
  return <section id="rewards" aria-label="Practice rewards" className={styles.panel} style={skin(wallet.active)}>
    <div className={styles.row}>
      <Crest kind={wallet.active} />
      <div className="flex-1 sm:flex-none">
        <p className={styles.eyebrow}>{wallet.shared_demo && "Shared demo · "}Level {wallet.level}</p>
        <strong className="text-white">{current?.title}</strong>
      </div>
      <div className={styles.track}>
        <div className="mb-2 flex justify-between gap-3 text-xs text-slate-300">
          <span>{wallet.earned} lifetime points</span><span>{wallet.level_size - progress} to level {wallet.level + 1}</span>
        </div>
        <div role="progressbar" aria-label="Level progress" aria-valuemin={0} aria-valuemax={wallet.level_size} aria-valuenow={progress} className={styles.rail}>
          <div style={{ width: `${100 * progress / wallet.level_size}%` }} />
        </div>
      </div>
      <button type="button" className={styles.button} aria-controls="card-shop" aria-expanded={open} onClick={() => setOpen(!open)}>
        {wallet.balance} pts · {open ? "Close" : "Rewards"} {open ? "−" : "+"}
      </button>
    </div>
    {current && <div className={styles.mission}>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className={styles.eyebrow}>{mastered ? "Mastered" : "Active challenge"}</span>
          <span className={styles.pips} aria-hidden="true">
            {Array.from({ length: wallet.needed }, (_, i) => <i key={i} data-won={i < wins} />)}
          </span>
          <span className="text-xs font-medium text-slate-200">{wins}/{wallet.needed} wins {!mastered && `· +${current.bonus} pts at mastery`}</span>
        </div>
        <p className={styles.small}>{mastered ? "Equip another card to start the next challenge." :
          `${current.goal} and score ${current.target}+ in ${skillNames[current.stage]}.`}</p>
      </div>
      {mastered ? <button type="button" className={styles.play} onClick={() => setOpen(true)}>Choose card →</button>
        : <button type="button" className={styles.play} disabled={disabled || pending}
            onClick={() => onPlay({ archetypeOverride: current.buyer, difficultyOverride: current.difficulty })}>
          Play · {current.difficulty} →
        </button>}
    </div>}
    <div hidden={!open} id="card-shop" className="mt-5 border-t border-white/10 pt-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold text-white">Your player cards</h2>
        <span className={styles.small}>{wallet.calls} scored calls · Best {wallet.best == null ? "—" : wallet.best + "/100"}</span>
      </div>
      <p className={styles.small}>Take two different turns to earn your methodology score in points, plus 15 for scoring 80+ and 10 for beating your best. Short calls earn 10%. Retries don’t count.</p>
      <div className="my-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        {wallet.cards.map(card => {
          const owned = wallet.owned.includes(card.key);
          const active = card.key === wallet.active;
          const short = !owned && wallet.balance < card.price;
          return <button type="button" className={styles.card} style={skin(card.key)} key={card.key}
            disabled={pending || active || short} aria-pressed={active} onClick={() => void equip(card)}>
            <Crest kind={card.key} />
            <strong className="text-sm">{card.title}</strong>
            <span className="text-xs text-slate-200">{skillNames[card.stage]} {card.target}+ · {wallet.wins[card.key] ?? 0}/{wallet.needed}</span>
            <span className="text-xs">{active ? "✓ Equipped" : owned ? "Equip free" : short ? `${card.price} pts · ${card.price - wallet.balance} to go` : `Unlock for ${card.price} pts`}</span>
          </button>;
        })}
      </div>
      <p className={styles.small}>Hit the equipped goal on three calls to earn its bonus once. Any new scored call counts. Unlock once and switch freely without losing wins or levels.</p>
      {wallet.recent.length > 0 && <details className="mt-3 text-xs text-slate-300">
        <summary className="cursor-pointer py-2 font-semibold">Recent points activity</summary>
        <ul>{wallet.recent.map((event, i) => <li key={i} className="flex justify-between border-t border-white/10 py-2">
          <span>{event.label}</span><span className={event.amount < 0 ? "text-amber-200" : "text-emerald-200"}>
            {event.amount > 0 && "+"}{event.amount} pts</span>
        </li>)}</ul>
      </details>}
      <p role="status" className="text-sm text-emerald-200">{notice}</p>
      {error && <p role="alert" className="text-sm text-rose-200">{error}</p>}
    </div>
  </section>;
}
