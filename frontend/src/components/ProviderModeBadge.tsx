"use client";

import type { ActualProviders, ProviderModeInfo, ProviderModeKey } from "@/lib/api";

interface ProviderModeBadgeProps {
  modeInfo?: ProviderModeInfo | null;
  modeKey?: ProviderModeKey | null;
  actualProviders?: ActualProviders | null;
  isFallback?: boolean;
  variant?: "compact" | "strip";
  className?: string;
}

const ACCENT_MAP: Record<
  string,
  {
    shell: string;
    dot: string;
    label: string;
    chip: string;
  }
> = {
  sky: {
    shell: "border-sky-400/45 bg-sky-500/14 text-sky-100 shadow-[0_0_24px_-10px_rgba(56,189,248,0.65)]",
    dot: "bg-sky-300",
    label: "text-sky-200",
    chip: "border-sky-300/25 bg-sky-950/55 text-sky-100",
  },
  emerald: {
    shell: "border-emerald-400/45 bg-emerald-500/14 text-emerald-100 shadow-[0_0_24px_-10px_rgba(52,211,153,0.65)]",
    dot: "bg-emerald-300",
    label: "text-emerald-200",
    chip: "border-emerald-300/25 bg-emerald-950/55 text-emerald-100",
  },
  amber: {
    shell: "border-amber-400/45 bg-amber-500/14 text-amber-100 shadow-[0_0_24px_-10px_rgba(251,191,36,0.65)]",
    dot: "bg-amber-300",
    label: "text-amber-200",
    chip: "border-amber-300/25 bg-amber-950/55 text-amber-100",
  },
  slate: {
    shell: "border-slate-400/35 bg-slate-500/14 text-slate-100",
    dot: "bg-slate-300",
    label: "text-slate-200",
    chip: "border-slate-300/20 bg-slate-900/65 text-slate-200",
  },
};

const FALLBACK_LABELS: Record<ProviderModeKey, { badge: string; accent: string }> = {
  gemini_all: { badge: "MODE 1 · ALL-GEMINI", accent: "sky" },
  hybrid_cf_gemini: { badge: "MODE 2 · HYBRID FREE", accent: "emerald" },
  gemini_sarvam_voice: { badge: "MODE 3 · GEMINI + SARVAM", accent: "amber" },
  legacy: { badge: "STANDARD", accent: "slate" },
};

function shortProviderName(name?: string | null): string {
  if (!name) return "—";
  const n = name.toLowerCase();
  if (n.includes("local_rule")) return "Fallback";
  if (n.includes("browser")) return "Browser";
  if (n.includes("cloudflare")) return "CF Whisper";
  if (n.includes("gemini_transcribe")) return "Gemini STT";
  if (n.includes("gemini_tts")) return "Gemini TTS";
  if (n.includes("gemini")) return "Gemini";
  if (n.includes("sarvam")) return "Sarvam";
  if (n.includes("groq")) return "Groq";
  if (n.includes("eleven")) return "11Labs";
  return name;
}

export function ProviderModeBadge({
  modeInfo,
  modeKey,
  actualProviders,
  isFallback = false,
  variant = "compact",
  className = "",
}: ProviderModeBadgeProps) {
  const resolvedKey: ProviderModeKey = modeInfo?.id || modeKey || "legacy";
  const fallbackMeta = FALLBACK_LABELS[resolvedKey] || FALLBACK_LABELS.legacy;
  const accent = ACCENT_MAP[modeInfo?.accent || fallbackMeta.accent] || ACCENT_MAP.slate;
  const badgeText = modeInfo?.badge || fallbackMeta.badge;
  const missingKeys = modeInfo?.missing_keys || [];
  const needsKey = modeInfo ? !modeInfo.ready : false;

  const tooltip = needsKey
    ? `Missing env keys in lab: ${missingKeys.join(", ")}`
    : isFallback
      ? "One or more providers fell back on the last turn"
      : modeInfo?.tagline || badgeText;

  if (variant === "compact") {
    return (
      <span
        title={tooltip}
        className={`inline-flex max-w-full items-center gap-1.5 rounded-full border px-2.5 py-1 font-mono text-[10px] font-semibold tracking-wider backdrop-blur-md transition ${accent.shell} ${className}`}
      >
        <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${isFallback ? "animate-pulse bg-amber-300" : accent.dot}`} />
        <span className="truncate">{badgeText}</span>
        {isFallback ? (
          <span className="shrink-0 rounded-full border border-amber-300/40 bg-amber-500/20 px-1.5 py-0.5 text-[9px] font-bold text-amber-100">
            FALLBACK
          </span>
        ) : needsKey ? (
          <span className="shrink-0 rounded-full border border-amber-300/35 bg-amber-500/18 px-1.5 py-0.5 text-[9px] font-semibold text-amber-100">
            KEY
          </span>
        ) : null}
      </span>
    );
  }

  const brainLabel = actualProviders?.brain
    ? shortProviderName(actualProviders.brain)
    : shortProviderName(modeInfo?.components.brain.provider);
  const sttLabel = actualProviders?.stt && actualProviders.stt !== "none"
    ? shortProviderName(actualProviders.stt)
    : shortProviderName(modeInfo?.components.stt.provider);
  const ttsLabel = actualProviders?.tts
    ? shortProviderName(actualProviders.tts)
    : shortProviderName(modeInfo?.components.tts.provider);

  const brainLive = actualProviders?.brain
    ? !actualProviders.brain.includes("fallback")
    : Boolean(modeInfo?.components.brain.configured);
  const sttLive = actualProviders?.stt && actualProviders.stt !== "none"
    ? actualProviders.stt !== "browser"
    : Boolean(modeInfo?.components.stt.configured);
  const ttsLive = actualProviders?.tts
    ? !actualProviders.tts.includes("browser")
    : Boolean(modeInfo?.components.tts.configured);

  return (
    <div
      role="status"
      aria-live="polite"
      title={tooltip}
      className={`flex flex-wrap items-center justify-between gap-2 rounded-2xl border px-3 py-2 backdrop-blur-xl transition ${accent.shell} ${className}`}
    >
      <div className="flex min-w-0 items-center gap-2">
        <span className={`h-2 w-2 shrink-0 rounded-full ${isFallback ? "animate-pulse bg-amber-300" : accent.dot}`} />
        <span className="truncate font-mono text-[11px] font-bold tracking-wider">{badgeText}</span>
        {isFallback ? (
          <span className="shrink-0 rounded-full border border-amber-300/45 bg-amber-500/25 px-2 py-0.5 font-mono text-[10px] font-bold text-amber-100">
            FALLBACK ACTIVE
          </span>
        ) : needsKey ? (
          <span className="shrink-0 rounded-full border border-amber-300/40 bg-amber-500/20 px-2 py-0.5 font-mono text-[10px] font-semibold text-amber-100">
            KEY NEEDED
          </span>
        ) : (
          <span className="shrink-0 rounded-full border border-emerald-300/35 bg-emerald-500/18 px-2 py-0.5 font-mono text-[10px] font-semibold text-emerald-100">
            LIVE
          </span>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-1.5 font-mono text-[10px]">
        {[
          { k: "Brain", v: brainLabel, ok: brainLive },
          { k: "STT", v: sttLabel, ok: sttLive },
          { k: "TTS", v: ttsLabel, ok: ttsLive },
        ].map((item) => (
          <span
            key={item.k}
            className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 ${accent.chip}`}
          >
            <span className={`h-1.5 w-1.5 rounded-full ${item.ok ? "bg-emerald-300" : "bg-amber-300"}`} />
            <span className="opacity-70">{item.k}:</span>
            <strong className="font-semibold">{item.v}</strong>
          </span>
        ))}
      </div>
    </div>
  );
}
