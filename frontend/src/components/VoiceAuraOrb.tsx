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
    ? "border-cyan-300/65"
    : isRecording
    ? "border-rose-300/60"
    : isAiSpeaking
    ? "border-sky-300/65"
    : isRinging
    ? "border-amber-300/60"
    : "border-sky-200/20";

  const coreClass = coworkListening
    ? "from-cyan-300/40 to-sky-500/25 border-cyan-200/70 text-cyan-50 shadow-[inset_0_1px_0_rgba(255,255,255,0.4),0_0_30px_rgba(34,211,238,0.42)]"
    : isRecording
    ? "from-rose-400/35 to-pink-500/25 border-rose-300/65 text-rose-50 shadow-[inset_0_1px_0_rgba(255,255,255,0.35),0_0_28px_rgba(251,113,133,0.4)]"
    : isAiSpeaking
    ? "from-sky-300/40 to-cyan-500/25 border-sky-200/75 text-white shadow-[inset_0_1px_0_rgba(255,255,255,0.45),0_0_32px_rgba(56,189,248,0.48)]"
    : isRinging
    ? "from-amber-300/35 to-orange-400/20 border-amber-200/65 text-amber-50 shadow-[0_0_26px_rgba(245,158,11,0.34)]"
    : "from-sky-300/25 to-cyan-400/15 border-sky-200/30 text-sky-50 shadow-[inset_0_1px_0_rgba(255,255,255,0.28)]";

  const barColor = coworkListening
    ? "bg-cyan-200"
    : isRecording
    ? "bg-rose-200"
    : isAiSpeaking
    ? "bg-sky-200"
    : "bg-amber-200";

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
