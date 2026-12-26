export function LiquidSkyBackdrop() {
  return (
    <div
      className="pointer-events-none fixed inset-0 z-0 overflow-hidden select-none"
      aria-hidden="true"
    >
      {/* Calm atmospheric sky-blue base gradient */}
      <div
        className="absolute inset-0"
        style={{
          background:
            "radial-gradient(ellipse 110% 75% at 50% -15%, rgba(56, 189, 248, 0.28), transparent 62%), radial-gradient(ellipse 80% 60% at 88% 12%, rgba(125, 211, 252, 0.18), transparent 58%), radial-gradient(ellipse 75% 55% at 10% 85%, rgba(45, 212, 191, 0.14), transparent 60%), linear-gradient(165deg, #071b34 0%, #0b2b50 38%, #0e3866 72%, #071f3b 100%)",
        }}
      />

      {/* Crisp luminous dot-grid */}
      <div className="bg-dot-grid absolute inset-0 opacity-70" />

      {/* Drifting Liquid Glass light orbs */}
      <div
        className="animate-liquid-orb-1 absolute -left-[10vw] -top-[12vw] h-[46vw] w-[46vw] rounded-full blur-[96px]"
        style={{
          background:
            "radial-gradient(circle, rgba(56, 189, 248, 0.36) 0%, rgba(14, 165, 233, 0.14) 48%, transparent 72%)",
        }}
      />
      <div
        className="animate-liquid-orb-2 absolute -right-[8vw] top-[14vh] h-[40vw] w-[40vw] rounded-full blur-[92px]"
        style={{
          background:
            "radial-gradient(circle, rgba(125, 211, 252, 0.30) 0%, rgba(186, 230, 253, 0.12) 50%, transparent 72%)",
        }}
      />
      <div
        className="animate-liquid-orb-3 absolute bottom-[-16vw] left-[24vw] h-[42vw] w-[42vw] rounded-full blur-[100px]"
        style={{
          background:
            "radial-gradient(circle, rgba(94, 234, 212, 0.22) 0%, rgba(56, 189, 248, 0.10) 52%, transparent 72%)",
        }}
      />

      {/* Animated SVG Liquid Caustic Wave Ribbons */}
      <svg
        className="animate-liquid-wave-slow absolute -bottom-6 left-0 h-[34vh] w-[200%] opacity-45"
        viewBox="0 0 2880 320"
        preserveAspectRatio="none"
      >
        <defs>
          <linearGradient id="skyWaveGrad1" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="rgba(125, 211, 252, 0.04)" />
            <stop offset="30%" stopColor="rgba(56, 189, 248, 0.24)" />
            <stop offset="65%" stopColor="rgba(186, 230, 253, 0.28)" />
            <stop offset="100%" stopColor="rgba(125, 211, 252, 0.04)" />
          </linearGradient>
        </defs>
        <path
          fill="url(#skyWaveGrad1)"
          d="M0,192 C240,120 480,260 720,192 C960,124 1200,260 1440,192 C1680,120 1920,260 2160,192 C2400,124 2640,260 2880,192 L2880,320 L0,320 Z"
        />
      </svg>

      <svg
        className="animate-liquid-wave-reverse absolute -bottom-10 left-0 h-[28vh] w-[200%] opacity-40"
        viewBox="0 0 2880 320"
        preserveAspectRatio="none"
      >
        <defs>
          <linearGradient id="skyWaveGrad2" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="rgba(94, 234, 212, 0.06)" />
            <stop offset="40%" stopColor="rgba(103, 232, 249, 0.22)" />
            <stop offset="75%" stopColor="rgba(56, 189, 248, 0.24)" />
            <stop offset="100%" stopColor="rgba(94, 234, 212, 0.06)" />
          </linearGradient>
        </defs>
        <path
          fill="url(#skyWaveGrad2)"
          d="M0,224 C320,150 560,290 880,220 C1160,160 1320,270 1440,224 C1760,150 2000,290 2320,220 C2600,160 2760,270 2880,224 L2880,320 L0,320 Z"
        />
      </svg>

      {/* Subtle floating luminous sky bokeh motes */}
      {[
        { left: "10%", size: "h-2 w-2", delay: "0s", dur: "16s" },
        { left: "22%", size: "h-1.5 w-1.5", delay: "-4s", dur: "19s" },
        { left: "36%", size: "h-2.5 w-2.5", delay: "-8s", dur: "22s" },
        { left: "51%", size: "h-1.5 w-1.5", delay: "-2s", dur: "17s" },
        { left: "64%", size: "h-2 w-2", delay: "-10s", dur: "20s" },
        { left: "77%", size: "h-3 w-3", delay: "-6s", dur: "24s" },
        { left: "88%", size: "h-1.5 w-1.5", delay: "-12s", dur: "18s" },
        { left: "94%", size: "h-2 w-2", delay: "-3s", dur: "21s" },
      ].map((mote, i) => (
        <span
          key={i}
          className={`animate-mote-rise absolute -bottom-4 rounded-full bg-sky-200/45 shadow-[0_0_12px_rgba(125,211,252,0.7)] ${mote.size}`}
          style={{
            left: mote.left,
            animationDelay: mote.delay,
            animationDuration: mote.dur,
          }}
        />
      ))}
    </div>
  );
}
