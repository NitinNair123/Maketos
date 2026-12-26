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
    ? "border-cyan-600/60"
    : isRecording
    ? "border-rose-500/60"
    : isAiSpeaking
    ? "border-sky-500/60"
    : isRinging
    ? "border-amber-500/60"
    : "border-slate-200";

  const coreClass = coworkListening
    ? "from-cyan-50 to-white border-cyan-600 text-cyan-900 shadow-[0_4px_16px_-4px_rgba(8,145,178,0.25)]"
    : isRecording
    ? "from-rose-50 to-white border-rose-500 text-rose-900 shadow-[0_4px_16px_-4px_rgba(244,63,94,0.22)]"
    : isAiSpeaking
    ? "from-sky-100 to-white border-sky-500 text-sky-900 shadow-[0_4px_18px_-4px_rgba(2,132,199,0.24)]"
    : isRinging
    ? "from-amber-50 to-white border-amber-500 text-amber-900 shadow-[0_4px_16px_-4px_rgba(217,119,6,0.22)]"
    : "from-white to-slate-50 border-slate-200 text-slate-800 shadow-[0_1px_3px_rgba(15,23,42,0.06)]";

  const barColor = coworkListening
    ? "bg-cyan-600"
    : isRecording
    ? "bg-rose-500"
    : isAiSpeaking
    ? "bg-sky-500"
    : "bg-amber-500";

  const micScale = isRecording ? 1 + Math.min(0.18, Math.max(0, micLevel) * 0.25) : 1;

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
              className={`animate-ring-pulse pointer-events-none absolute inset-0 rounded-full border ${ringClass}`}
              aria-hidden="true"
            />
            <span
              className={`animate-ring-pulse pointer-events-none absolute inset-0 rounded-full border ${ringClass}`}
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
              className={`animate-wave-bar rounded-full ${barColor} ${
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
