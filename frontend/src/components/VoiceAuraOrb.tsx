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
    ? "border-cyan-300/60"
    : isRecording
    ? "border-rose-300/60"
    : isAiSpeaking
    ? "border-sky-300/60"
    : isRinging
    ? "border-amber-300/60"
    : "border-slate-400/20";

  const coreClass = coworkListening
    ? "from-cyan-300/30 to-sky-600/30 border-cyan-200/65 text-cyan-50 shadow-[inset_0_1px_0_rgba(255,255,255,0.35),0_0_26px_rgba(34,211,238,0.35)]"
    : isRecording
    ? "from-rose-400/30 to-pink-600/25 border-rose-200/60 text-rose-50 shadow-[inset_0_1px_0_rgba(255,255,255,0.3),0_0_24px_rgba(251,113,133,0.35)]"
    : isAiSpeaking
    ? "from-sky-300/32 to-blue-600/28 border-sky-200/65 text-white shadow-[inset_0_1px_0_rgba(255,255,255,0.38),0_0_28px_rgba(56,189,248,0.4)]"
    : isRinging
    ? "from-amber-300/28 to-orange-500/20 border-amber-200/60 text-amber-50 shadow-[inset_0_1px_0_rgba(255,255,255,0.28),0_0_22px_rgba(245,158,11,0.3)]"
    : "from-slate-600/40 to-slate-800/50 border-sky-200/25 text-slate-100 shadow-[inset_0_1px_0_rgba(255,255,255,0.18)]";

  const barColor = coworkListening
    ? "bg-cyan-300"
    : isRecording
    ? "bg-rose-300"
    : isAiSpeaking
    ? "bg-sky-300"
    : "bg-amber-300";

  const micScale = isRecording ? 1 + Math.min(0.14, Math.max(0, micLevel) * 0.22) : 1;

  return (
    <div className="relative flex shrink-0 flex-col items-center justify-center">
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
              style={{ animationDelay: "0.95s" }}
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
                isLg ? "h-3.5 w-1" : "h-2.5 w-0.5"
              }`}
              style={{ animationDelay: `${idx * 120}ms` }}
            />
          ))}
        </div>
      )}
    </div>
  );
}
