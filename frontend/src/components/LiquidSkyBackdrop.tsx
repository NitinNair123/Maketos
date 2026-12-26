export function LiquidSkyBackdrop() {
  return (
    <div
      className="pointer-events-none fixed inset-0 z-0 overflow-hidden select-none"
      aria-hidden="true"
    >
      {/* Calm deep slate-navy atmospheric base */}
      <div
        className="absolute inset-0"
        style={{
          background:
            "radial-gradient(ellipse 80% 48% at 50% -10%, rgba(56, 189, 248, 0.18), transparent 64%), radial-gradient(ellipse 52% 42% at 88% 12%, rgba(99, 102, 241, 0.12), transparent 60%), radial-gradient(ellipse 55% 44% at 10% 94%, rgba(20, 184, 166, 0.1), transparent 62%), linear-gradient(180deg, #060d1a 0%, #081224 46%, #060f1e 100%)",
        }}
      />

      {/* Subtle architectural dot texture masked strictly to the upper horizon */}
      <div
        className="absolute inset-x-0 top-0 h-[52vh] opacity-40"
        style={{
          backgroundImage:
            "radial-gradient(rgba(148, 163, 184, 0.24) 1px, transparent 1px)",
          backgroundSize: "28px 28px",
          maskImage:
            "radial-gradient(ellipse 75% 78% at 50% 0%, #000 0%, rgba(0, 0, 0, 0.4) 55%, transparent 100%)",
          WebkitMaskImage:
            "radial-gradient(ellipse 75% 78% at 50% 0%, #000 0%, rgba(0, 0, 0, 0.4) 55%, transparent 100%)",
        }}
      />

      {/* Fine top specular horizon hairline */}
      <div
        className="absolute inset-x-0 top-0 h-px opacity-50"
        style={{
          background:
            "linear-gradient(90deg, transparent 5%, rgba(125, 211, 252, 0.45) 50%, transparent 95%)",
        }}
      />

      {/* Soft perimeter vignette keeping main reading column crisp */}
      <div
        className="absolute inset-0"
        style={{
          background:
            "radial-gradient(ellipse 100% 80% at 50% 45%, transparent 45%, rgba(2, 6, 23, 0.55) 100%)",
        }}
      />
    </div>
  );
}
