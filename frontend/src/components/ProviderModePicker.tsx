"use client";

import type { ProviderModeInfo, ProviderModeKey } from "@/lib/api";

interface ProviderModePickerProps {
  modes: ProviderModeInfo[];
  value: ProviderModeKey;
  onChange: (mode: ProviderModeKey) => void;
}

const CARD_STYLES: Record<
  string,
  {
    active: string;
    num: string;
    dot: string;
    glow: string;
  }
> = {
  sky: {
    active: "border-sky-300/70 bg-sky-500/[0.14] shadow-[0_0_28px_-10px_rgba(56,189,248,0.65)]",
    num: "border-sky-300/40 bg-sky-400/15 text-sky-100",
    dot: "bg-sky-300",
    glow: "ring-1 ring-sky-300/35",
  },
  emerald: {
    active: "border-emerald-300/70 bg-emerald-500/[0.14] shadow-[0_0_28px_-10px_rgba(52,211,153,0.65)]",
    num: "border-emerald-300/40 bg-emerald-400/15 text-emerald-100",
    dot: "bg-emerald-300",
    glow: "ring-1 ring-emerald-300/35",
  },
  amber: {
    active: "border-amber-300/70 bg-amber-500/[0.14] shadow-[0_0_28px_-10px_rgba(251,191,36,0.65)]",
    num: "border-amber-300/40 bg-amber-400/15 text-amber-100",
    dot: "bg-amber-300",
    glow: "ring-1 ring-amber-300/35",
  },
};

function shortLabel(provider: string): string {
  if (provider === "cloudflare") return "CF Whisper";
  if (provider === "gemini") return "Gemini";
  if (provider === "sarvam") return "Sarvam";
  if (provider === "groq") return "Groq";
  return provider;
}

export function ProviderModePicker({ modes, value, onChange }: ProviderModePickerProps) {
  if (!modes.length) return null;

  return (
    <div className="space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs font-medium text-slate-200">AI Provider Mode</span>
        <span className="rounded-full border border-white/15 bg-white/[0.06] px-2 py-0.5 font-mono text-[10px] font-medium text-slate-300">
          Switch &amp; compare all 3
        </span>
      </div>

      <div
        role="radiogroup"
        aria-label="Select AI provider mode"
        className="grid gap-2"
      >
        {modes.map((mode) => {
          const active = value === mode.id;
          const style = CARD_STYLES[mode.accent] || CARD_STYLES.sky;
          return (
            <button
              key={mode.id}
              type="button"
              role="radio"
              aria-checked={active}
              onClick={() => onChange(mode.id)}
              className={`group relative flex w-full flex-col gap-2 rounded-2xl border p-3 text-left transition duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-300 ${
                active
                  ? `${style.active} ${style.glow}`
                  : "border-white/12 bg-slate-950/45 hover:border-white/25 hover:bg-white/[0.05]"
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <div className="flex min-w-0 items-center gap-2">
                  <span
                    className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-lg border font-mono text-[10px] font-bold ${
                      active ? style.num : "border-white/15 bg-white/[0.06] text-slate-300"
                    }`}
                  >
                    {mode.option_number}
                  </span>
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="truncate text-xs font-semibold text-white">{mode.label}</span>
                    </div>
                    <p className="mt-0.5 text-[11px] leading-snug text-slate-300/90">{mode.tagline}</p>
                  </div>
                </div>

                <span
                  title={
                    mode.ready
                      ? "All required keys configured"
                      : `Missing: ${mode.missing_keys.join(", ")}`
                  }
                  className={`shrink-0 rounded-full border px-2 py-0.5 font-mono text-[10px] font-semibold ${
                    mode.ready
                      ? "border-emerald-400/40 bg-emerald-500/15 text-emerald-200"
                      : "border-amber-400/35 bg-amber-500/14 text-amber-200"
                  }`}
                >
                  {mode.ready ? "Live Ready" : "Needs Key"}
                </span>
              </div>

              <div className="flex flex-wrap items-center gap-1.5 pl-8 font-mono text-[10px]">
                {[
                  { k: "Brain", c: mode.components.brain },
                  { k: "STT", c: mode.components.stt },
                  { k: "TTS", c: mode.components.tts },
                ].map(({ k, c }) => (
                  <span
                    key={k}
                    title={c.model}
                    className="inline-flex items-center gap-1 rounded-full border border-white/12 bg-black/25 px-2 py-0.5 text-slate-200"
                  >
                    <span className={`h-1.5 w-1.5 rounded-full ${c.configured ? "bg-emerald-300" : "bg-amber-300"}`} />
                    <span className="text-slate-400">{k}:</span>
                    <strong className="font-semibold text-white">{shortLabel(c.provider)}</strong>
                  </span>
                ))}
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}
