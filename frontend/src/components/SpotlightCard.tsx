"use client";

import type { CSSProperties, MouseEvent, ReactNode } from "react";

interface SpotlightCardProps {
  children: ReactNode;
  className?: string;
  active?: boolean;
  accentColor?: string;
  onClick?: () => void;
  role?: string;
  tabIndex?: number;
}

export function SpotlightCard({
  children,
  className = "",
  active = false,
  accentColor = "rgba(16, 185, 129, 0.16)",
  onClick,
  role,
  tabIndex,
}: SpotlightCardProps) {
  const handleMouseMove = (e: MouseEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    e.currentTarget.style.setProperty("--mx", `${e.clientX - rect.left}px`);
    e.currentTarget.style.setProperty("--my", `${e.clientY - rect.top}px`);
  };

  const style = {
    "--spotlight-color": accentColor,
  } as CSSProperties;

  return (
    <div
      onMouseMove={handleMouseMove}
      onClick={onClick}
      role={role}
      tabIndex={tabIndex}
      style={style}
      className={`spotlight-card rounded-2xl border transition-all duration-200 hover:-translate-y-0.5 ${
        active
          ? "border-emerald-500/40 bg-emerald-500/[0.06] shadow-[0_0_24px_rgba(16,185,129,0.12)]"
          : "border-white/[0.08] bg-white/[0.025] hover:border-white/[0.16]"
      } ${className}`}
    >
      {children}
    </div>
  );
}
