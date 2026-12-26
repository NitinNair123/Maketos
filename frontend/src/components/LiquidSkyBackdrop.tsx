export function LiquidSkyBackdrop() {
  return (
    <div
      className="pointer-events-none fixed inset-0 z-0 overflow-hidden select-none bg-[#F6F8FB]"
      aria-hidden="true"
    >
      {/* Whisper-subtle calm sky-mist top wash */}
      <div
        className="absolute inset-0"
        style={{
          background:
            "radial-gradient(ellipse 90% 48% at 50% -14%, rgba(224, 242, 254, 0.85), transparent 68%), radial-gradient(ellipse 60% 38% at 88% 4%, rgba(236, 254, 255, 0.72), transparent 64%), radial-gradient(ellipse 52% 36% at 10% 8%, rgba(240, 249, 255, 0.78), transparent 62%)",
        }}
      />

      {/* Gentle slow-drifting sky-100 / cyan-50 breath */}
      <div
        className="animate-liquid-orb-1 absolute -top-[18vw] left-[8vw] h-[44vw] w-[54vw] rounded-full blur-[96px] opacity-60"
        style={{
          background:
            "radial-gradient(circle, rgba(224, 242, 254, 0.85) 0%, rgba(236, 254, 255, 0.35) 52%, transparent 74%)",
        }}
      />
      <div
        className="animate-liquid-orb-2 absolute -top-[14vw] right-[4vw] h-[38vw] w-[42vw] rounded-full blur-[92px] opacity-55"
        style={{
          background:
            "radial-gradient(circle, rgba(236, 254, 255, 0.85) 0%, rgba(224, 242, 254, 0.3) 50%, transparent 72%)",
        }}
      />

      {/* Subtle slate dot-grid at low opacity */}
      <div
        className="bg-dot-grid absolute inset-0 opacity-60"
        style={{
          maskImage: "linear-gradient(to bottom, rgba(0,0,0,0.65) 0%, rgba(0,0,0,0.22) 55%, transparent 100%)",
          WebkitMaskImage:
            "linear-gradient(to bottom, rgba(0,0,0,0.65) 0%, rgba(0,0,0,0.22) 55%, transparent 100%)",
        }}
      />
    </div>
  );
}
