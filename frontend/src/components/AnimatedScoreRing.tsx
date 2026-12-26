"use client";

import { useEffect, useId, useState } from "react";

type ScoreTone = "sky" | "emerald" | "amber" | "rose" | "violet";

interface AnimatedScoreRingProps {
  score: number;
  max?: number;
  size?: number;
  strokeWidth?: number;
  label?: string;
  sublabel?: string;
  tone?: ScoreTone;
  className?: string;
}

const TONE_PALETTE: Record<ScoreTone, { from: string; to: string; glow: string; text: string }> = {
  sky: {
    from: "#bae6fd",
    to: "#0ea5e9",
    glow: "rgba(56,189,248,0.55)",
    text: "text-sky-200",
  },
  emerald: {
    from: "#6ee7b7",
    to: "#14b8a6",
    glow: "rgba(45,212,191,0.48)",
    text: "text-emerald-200",
  },
  amber: {
    from: "#fde68a",
    to: "#f59e0b",
    glow: "rgba(245,158,11,0.42)",
    text: "text-amber-200",
  },
  rose: {
    from: "#fda4af",
    to: "#f43f5e",
    glow: "rgba(244,63,94,0.42)",
    text: "text-rose-200",
  },
  violet: {
    from: "#bae6fd",
    to: "#38bdf8",
    glow: "rgba(56,189,248,0.5)",
    text: "text-sky-200",
  },
};

function autoTone(pct: number): ScoreTone {
  if (pct >= 75) return "emerald";
  if (pct >= 50) return "amber";
  return "rose";
}

export function AnimatedScoreRing({
  score,
  max = 100,
  size = 88,
  strokeWidth = 7,
  label,
  sublabel,
  tone,
  className = "",
}: AnimatedScoreRingProps) {
  const gradId = useId();
  const safeMax = max > 0 ? max : 100;
  const clamped = Math.max(0, Math.min(safeMax, Number.isFinite(score) ? score : 0));
  const pct = (clamped / safeMax) * 100;
  const resolvedTone = tone ?? autoTone(pct);
  const palette = TONE_PALETTE[resolvedTone];

  const radius = (size - strokeWidth) / 2;
  const circumference = 2 * Math.PI * radius;

  const [displayScore, setDisplayScore] = useState<number>(0);
  const [dashOffset, setDashOffset] = useState<number>(circumference);

  useEffect(() => {
    const prefersReduced =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;

    if (prefersReduced) {
      setDisplayScore(Math.round(clamped));
      setDashOffset(circumference * (1 - pct / 100));
      return;
    }

    let rafId = 0;
    const duration = 760;
    const start = performance.now();
    const targetOffset = circumference * (1 - pct / 100);

    const frame = (now: number) => {
      const t = Math.min(1, (now - start) / duration);
      // Ease out cubic
      const eased = 1 - Math.pow(1 - t, 3);
      setDisplayScore(Math.round(clamped * eased));
      setDashOffset(circumference - (circumference - targetOffset) * eased);
      if (t < 1) {
        rafId = requestAnimationFrame(frame);
      }
    };

    rafId = requestAnimationFrame(frame);
    return () => cancelAnimationFrame(rafId);
  }, [clamped, pct, circumference]);

  return (
    <div
      className={`relative inline-flex flex-col items-center justify-center ${className}`}
      style={{ width: size, height: size }}
      aria-label={`${label ?? "Score"}: ${Math.round(clamped)} out of ${safeMax}`}
    >
      <svg width={size} height={size} className="-rotate-90" aria-hidden="true">
        <defs>
          <linearGradient id={gradId} x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor={palette.from} />
            <stop offset="100%" stopColor={palette.to} />
          </linearGradient>
        </defs>
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke="rgba(148, 163, 184, 0.16)"
          strokeWidth={strokeWidth}
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke={`url(#${gradId})`}
          strokeWidth={strokeWidth}
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={dashOffset}
          style={{ filter: `drop-shadow(0 0 6px ${palette.glow})` }}
        />
      </svg>
      <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
        <span className={`font-mono text-lg font-bold leading-none tabular-nums ${palette.text}`}>
          {displayScore}
        </span>
        {label && (
          <span className="mt-1 text-[10px] font-semibold uppercase tracking-wider text-slate-300">
            {label}
          </span>
        )}
        {sublabel && (
          <span className="font-mono text-[10px] text-slate-400">{sublabel}</span>
        )}
      </div>
    </div>
  );
}
