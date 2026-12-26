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
  accentColor = "rgba(14, 165, 233, 0.09)",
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
      className={`spotlight-card rounded-2xl border shadow-[0_1px_2px_rgba(15,23,42,0.04)] transition-all duration-200 hover:-translate-y-0.5 ${
        active
          ? "border-sky-500 bg-sky-50/40 ring-1 ring-sky-500/20"
          : "border-slate-200 bg-white hover:border-slate-300"
      } ${className}`}
    >
      {children}
    </div>
  );
}
