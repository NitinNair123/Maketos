"use client";

interface VoiceAuraOrbProps {
  initials: string;
  isAiSpeaking: boolean;
  isRecording: boolean;
  coworkListening?: boolean;
  isRinging?: boolean;
  micLevel?: number;
  size?: "sm" | "lg";
}

export function VoiceAuraOrb({
  initials,
  isAiSpeaking,
  isRecording,
  coworkListening = false,
  isRinging = false,
  micLevel = 0,
  size = "sm",
}: VoiceAuraOrbProps) {
  const isLg = size === "lg";
  const active = isAiSpeaking || isRecording || coworkListening || isRinging;

  const ringClass = coworkListening
    ? "border-cyan-400/55"
    : isRecording
    ? "border-rose-400/55"
    : isAiSpeaking
    ? "border-emerald-400/55"
    : isRinging
    ? "border-amber-400/55"
    : "border-white/10";

  const coreClass = coworkListening
    ? "from-cyan-500/35 to-blue-600/25 border-cyan-400/60 text-cyan-100 shadow-[0_0_26px_rgba(34,211,238,0.35)]"
    : isRecording
    ? "from-rose-500/35 to-pink-600/25 border-rose-400/60 text-rose-100 shadow-[0_0_26px_rgba(244,63,94,0.35)]"
    : isAiSpeaking
    ? "from-emerald-500/35 to-teal-600/25 border-emerald-400/60 text-emerald-100 shadow-[0_0_26px_rgba(16,185,129,0.35)]"
    : isRinging
    ? "from-amber-500/30 to-orange-600/20 border-amber-400/55 text-amber-100 shadow-[0_0_24px_rgba(245,158,11,0.3)]"
    : "from-violet-500/25 to-emerald-500/15 border-white/15 text-zinc-100";

  const barColor = coworkListening
    ? "bg-cyan-300"
    : isRecording
    ? "bg-rose-300"
    : isAiSpeaking
    ? "bg-emerald-300"
    : "bg-amber-300";

  const micScale = isRecording ? 1 + Math.min(0.18, Math.max(0, micLevel) * 0.25) : 1;

  return (
    <div className="relative flex flex-col items-center justify-center shrink-0">
      <div
        className={`relative flex items-center justify-center ${
          isLg ? "h-24 w-24" : "h-12 w-12"
        }`}
      >
        {active && (
          <>
            <span
              className={`pointer-events-none absolute inset-0 rounded-full border ${ringClass} animate-ring-pulse`}
              aria-hidden="true"
            />
            <span
              className={`pointer-events-none absolute inset-0 rounded-full border ${ringClass} animate-ring-pulse`}
              style={{ animationDelay: "0.9s" }}
              aria-hidden="true"
            />
          </>
        )}
        <div
          className={`relative flex items-center justify-center rounded-full border bg-gradient-to-br font-bold tracking-tight transition-transform duration-150 ${coreClass} ${
            isLg ? "h-20 w-20 text-2xl" : "h-11 w-11 text-sm"
          }`}
          style={{ transform: `scale(${micScale})` }}
        >
          {initials}
        </div>
      </div>

      {active && (
        <div
          className={`flex items-end justify-center gap-0.5 ${isLg ? "mt-3 h-4" : "mt-1 h-2.5"}`}
          aria-hidden="true"
        >
          {[0, 1, 2, 3, 4].map((idx) => (
            <span
              key={idx}
              className={`rounded-full ${barColor} animate-wave-bar ${
                isLg ? "w-1 h-3.5" : "w-0.5 h-2.5"
              }`}
              style={{ animationDelay: `${idx * 120}ms` }}
            />
          ))}
        </div>
      )}
    </div>
  );
}
